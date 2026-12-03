"""Multi-player HTTP + SSE server for Equation Traffic Light (The Devil's Plan)."""

from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import queue
import re
import secrets
import threading
import time
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

from equation_engine import (
    compute_traffic_light,
    normalize_input,
    validate_guess,
    validate_secret_equation,
)

PORT = int(os.environ.get("PORT", "8765"))
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
ROOM_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROOM_TTL_SECONDS = 60 * 60 * 6  # 6 hours


@dataclass
class PlayerState:
  seat: int
  token: str
  name: str
  ready: bool = False
  secret: Optional[str] = None
  pending_guess: Optional[str] = None
  history: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Room:
  room_id: str
  timer_enabled: bool = False
  setup_deadline: Optional[float] = None
  phase: str = "lobby"  # lobby | setup | playing | draw_replay | finished
  turn: int = 1
  round_number: int = 1
  winner_seat: Optional[int] = None
  players: dict[int, PlayerState] = field(default_factory=dict)
  subscribers: list[tuple[queue.Queue[str], Optional[str]]] = field(
      default_factory=list
  )
  updated_at: float = field(default_factory=time.time)


ROOMS: dict[str, Room] = {}
ROOMS_LOCK = threading.Lock()


def _generate_room_id() -> str:
  while True:
    code = "".join(secrets.choice(ROOM_CODE_ALPHABET) for _ in range(6))
    if code not in ROOMS:
      return code


def _find_player_by_token(room: Room, token: Optional[str]) -> Optional[PlayerState]:
  if not token:
    return None
  for p in room.players.values():
    if p.token == token:
      return p
  return None


def _sanitize_state(room: Room, viewer_token: Optional[str]) -> dict[str, Any]:
  viewer = _find_player_by_token(room, viewer_token)
  viewer_seat = viewer.seat if viewer else None
  opponent_seat = (2 if viewer_seat == 1 else 1) if viewer_seat else None

  reveal_secrets = room.phase in ("finished", "draw_replay")

  players_summary: dict[str, Any] = {}
  for seat in (1, 2):
    p = room.players.get(seat)
    if not p:
      players_summary[str(seat)] = None
      continue
    # Opponent's last turn summary (only counts of green/yellow, never the guess)
    opp_history_counts = [
        {
            "turn": h["turn"],
            "greens": h["greens"],
            "yellows": h["yellows"],
        }
        for h in p.history
    ]
    players_summary[str(seat)] = {
        "seat": seat,
        "name": p.name,
        "ready": p.ready,
        "hasSecret": p.secret is not None,
        "hasPendingGuess": p.pending_guess is not None,
        "historyCounts": opp_history_counts,
        "secret": p.secret if (reveal_secrets or seat == viewer_seat) else None,
    }

  my_history = viewer.history if viewer else []
  my_pending_guess = viewer.pending_guess if viewer else None
  my_secret = viewer.secret if viewer else None

  return {
      "roomId": room.room_id,
      "phase": room.phase,
      "turn": room.turn,
      "roundNumber": room.round_number,
      "timerEnabled": room.timer_enabled,
      "setupDeadline": room.setup_deadline,
      "winnerSeat": room.winner_seat,
      "viewerSeat": viewer_seat,
      "opponentSeat": opponent_seat,
      "players": players_summary,
      "mySecret": my_secret,
      "myPendingGuess": my_pending_guess,
      "myHistory": my_history,
  }


def _broadcast(room: Room) -> None:
  room.updated_at = time.time()
  dead: list[tuple[queue.Queue[str], Optional[str]]] = []
  for sub_q, tok in room.subscribers:
    payload = json.dumps(_sanitize_state(room, tok))
    try:
      sub_q.put_nowait(payload)
    except queue.Full:
      dead.append((sub_q, tok))
  for item in dead:
    if item in room.subscribers:
      room.subscribers.remove(item)


def _cleanup_old_rooms() -> None:
  now = time.time()
  stale = [
      rid
      for rid, r in ROOMS.items()
      if now - r.updated_at > ROOM_TTL_SECONDS
  ]
  for rid in stale:
    del ROOMS[rid]


class GameHandler(BaseHTTPRequestHandler):
  protocol_version = "HTTP/1.1"

  def log_message(self, format: str, *args: Any) -> None:
    # Keep logs concise
    pass

  def _send_json(self, status: int, data: Any) -> None:
    body = json.dumps(data).encode("utf-8")
    self.send_response(status)
    self.send_header("Content-Type", "application/json; charset=utf-8")
    self.send_header("Content-Length", str(len(body)))
    self.send_header("Cache-Control", "no-store")
    self.end_headers()
    self.wfile.write(body)

  def _read_json(self) -> dict[str, Any]:
    length = int(self.headers.get("Content-Length", "0"))
    if length <= 0:
      return {}
    raw = self.rfile.read(length)
    try:
      return json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError:
      return {}

  def _serve_index(self) -> None:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    index_path = os.path.join(STATIC_DIR, "index.html")
    if not os.path.exists(index_path):
      index_path = os.path.join(base_dir, "index.html")
    with open(index_path, "rb") as f:
      self.send_response(HTTPStatus.OK)
      self.send_header("Content-Type", "text/html; charset=utf-8")
      self.send_header("Content-Length", str(len(body)))
      self.send_header("Cache-Control", "no-store")
      self.end_headers()
      self.wfile.write(body)

  def do_GET(self) -> None:
    parsed = urlparse(self.path)
    path = parsed.path

    if path == "/" or re.fullmatch(r"/room/[A-Za-z0-9]{4,12}", path):
      self._serve_index()
      return

    m_state = re.fullmatch(r"/api/rooms/([A-Za-z0-9]+)/state", path)
    if m_state:
      room_id = m_state.group(1).upper()
      qs = parse_qs(parsed.query)
      token = qs.get("token", [None])[0]
      with ROOMS_LOCK:
        room = ROOMS.get(room_id)
        if not room:
          self._send_json(HTTPStatus.NOT_FOUND, {"error": "Room not found."})
          return
        self._send_json(HTTPStatus.OK, _sanitize_state(room, token))
      return

    m_events = re.fullmatch(r"/api/rooms/([A-Za-z0-9]+)/events", path)
    if m_events:
      room_id = m_events.group(1).upper()
      qs = parse_qs(parsed.query)
      token = qs.get("token", [None])[0]
      sub_q: queue.Queue[str] = queue.Queue(maxsize=32)
      with ROOMS_LOCK:
        room = ROOMS.get(room_id)
        if not room:
          self._send_json(HTTPStatus.NOT_FOUND, {"error": "Room not found."})
          return
        sub = (sub_q, token)
        room.subscribers.append(sub)
        initial = json.dumps(_sanitize_state(room, token))

      self.send_response(HTTPStatus.OK)
      self.send_header("Content-Type", "text/event-stream; charset=utf-8")
      self.send_header("Cache-Control", "no-cache")
      self.send_header("Connection", "keep-alive")
      self.send_header("X-Accel-Buffering", "no")
      self.end_headers()

      try:
        self.wfile.write(f"data: {initial}\n\n".encode("utf-8"))
        self.wfile.flush()
        while True:
          try:
            msg = sub_q.get(timeout=15)
            self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
            self.wfile.flush()
          except queue.Empty:
            self.wfile.write(b": keepalive\n\n")
            self.wfile.flush()
      except (BrokenPipeError, ConnectionResetError, OSError):
        pass
      finally:
        with ROOMS_LOCK:
          if room_id in ROOMS and sub in ROOMS[room_id].subscribers:
            ROOMS[room_id].subscribers.remove(sub)
      return

    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

  def do_POST(self) -> None:
    parsed = urlparse(self.path)
    path = parsed.path
    data = self._read_json()

    if path == "/api/validate-secret":
      eq = str(data.get("equation", ""))
      ok, err = validate_secret_equation(eq)
      self._send_json(HTTPStatus.OK, {"ok": ok, "error": err})
      return

    if path == "/api/rooms":
      name = str(data.get("name", "Player 1")).strip()[:24] or "Player 1"
      timer_enabled = bool(data.get("timerEnabled", False))
      with ROOMS_LOCK:
        _cleanup_old_rooms()
        room_id = _generate_room_id()
        token = secrets.token_urlsafe(16)
        room = Room(room_id=room_id, timer_enabled=timer_enabled)
        room.players[1] = PlayerState(seat=1, token=token, name=name)
        ROOMS[room_id] = room
      self._send_json(
          HTTPStatus.OK,
          {"roomId": room_id, "playerToken": token, "seat": 1},
      )
      return

    m_action = re.fullmatch(
        r"/api/rooms/([A-Za-z0-9]+)/(join|name|ready|secret|guess|rematch)",
        path,
    )
    if not m_action:
      self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
      return

    room_id = m_action.group(1).upper()
    action = m_action.group(2)
    token = data.get("token")

    with ROOMS_LOCK:
      room = ROOMS.get(room_id)
      if not room:
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Room not found."})
        return

      if action == "join":
        existing = _find_player_by_token(room, token)
        if existing:
          self._send_json(
              HTTPStatus.OK,
              {
                  "roomId": room.room_id,
                  "playerToken": existing.token,
                  "seat": existing.seat,
              },
          )
          return

        name = str(data.get("name", "")).strip()[:24]
        if 1 not in room.players:
          seat = 1
          default_name = "Player 1"
        elif 2 not in room.players:
          seat = 2
          default_name = "Player 2"
        else:
          self._send_json(
              HTTPStatus.CONFLICT,
              {"error": "Room already has 2 players."},
          )
          return

        new_token = secrets.token_urlsafe(16)
        room.players[seat] = PlayerState(
            seat=seat, token=new_token, name=name or default_name
        )
        _broadcast(room)
        self._send_json(
            HTTPStatus.OK,
            {"roomId": room.room_id, "playerToken": new_token, "seat": seat},
        )
        return

      player = _find_player_by_token(room, token)
      if not player:
        self._send_json(
            HTTPStatus.UNAUTHORIZED, {"error": "Invalid player token."}
        )
        return

      if action == "name":
        new_name = str(data.get("name", "")).strip()[:24]
        if new_name:
          player.name = new_name
          _broadcast(room)
        self._send_json(HTTPStatus.OK, {"ok": True})
        return

      if action == "ready":
        if room.phase != "lobby":
          self._send_json(
              HTTPStatus.BAD_REQUEST, {"error": "Not in lobby phase."}
          )
          return
        player.ready = not player.ready
        if (
            1 in room.players
            and 2 in room.players
            and room.players[1].ready
            and room.players[2].ready
        ):
          room.phase = "setup"
          if room.timer_enabled:
            room.setup_deadline = time.time() + 300
        _broadcast(room)
        self._send_json(HTTPStatus.OK, {"ok": True})
        return

      if action == "secret":
        if room.phase != "setup":
          self._send_json(
              HTTPStatus.BAD_REQUEST, {"error": "Not in setup phase."}
          )
          return
        eq = normalize_input(str(data.get("equation", "")))
        ok, err = validate_secret_equation(eq)
        if not ok:
          self._send_json(HTTPStatus.BAD_REQUEST, {"error": err})
          return
        player.secret = eq
        if (
            1 in room.players
            and 2 in room.players
            and room.players[1].secret is not None
            and room.players[2].secret is not None
        ):
          room.phase = "playing"
          room.turn = 1
          room.setup_deadline = None
        _broadcast(room)
        self._send_json(HTTPStatus.OK, {"ok": True})
        return

      if action == "guess":
        if room.phase != "playing":
          self._send_json(
              HTTPStatus.BAD_REQUEST, {"error": "Game is not in playing phase."}
          )
          return
        if player.pending_guess is not None:
          self._send_json(
              HTTPStatus.BAD_REQUEST,
              {"error": "You already submitted a guess this turn."},
          )
          return
        guess = normalize_input(str(data.get("guess", "")))
        ok, err = validate_guess(guess)
        if not ok:
          self._send_json(HTTPStatus.BAD_REQUEST, {"error": err})
          return

        player.pending_guess = guess
        p1 = room.players.get(1)
        p2 = room.players.get(2)
        if (
            p1
            and p2
            and p1.pending_guess is not None
            and p2.pending_guess is not None
            and p1.secret is not None
            and p2.secret is not None
        ):
          fb1 = compute_traffic_light(p1.pending_guess, p2.secret)
          fb2 = compute_traffic_light(p2.pending_guess, p1.secret)

          g1 = fb1.count("green")
          y1 = fb1.count("yellow")
          g2 = fb2.count("green")
          y2 = fb2.count("yellow")

          p1.history.append({
              "turn": room.turn,
              "guess": p1.pending_guess,
              "feedback": fb1,
              "greens": g1,
              "yellows": y1,
          })
          p2.history.append({
              "turn": room.turn,
              "guess": p2.pending_guess,
              "feedback": fb2,
              "greens": g2,
              "yellows": y2,
          })
          p1.pending_guess = None
          p2.pending_guess = None

          p1_solved = g1 == 9
          p2_solved = g2 == 9
          if p1_solved and p2_solved:
            room.phase = "draw_replay"
          elif p1_solved:
            room.phase = "finished"
            room.winner_seat = 1
          elif p2_solved:
            room.phase = "finished"
            room.winner_seat = 2
          else:
            room.turn += 1

        _broadcast(room)
        self._send_json(HTTPStatus.OK, {"ok": True})
        return

      if action == "rematch":
        if room.phase not in ("finished", "draw_replay"):
          self._send_json(
              HTTPStatus.BAD_REQUEST, {"error": "Round is not over yet."}
          )
          return
        room.round_number += 1
        room.turn = 1
        room.winner_seat = None
        room.phase = "setup"
        room.setup_deadline = (time.time() + 300) if room.timer_enabled else None
        for p in room.players.values():
          p.secret = None
          p.pending_guess = None
          p.history = []
        _broadcast(room)
        self._send_json(HTTPStatus.OK, {"ok": True})
        return


def main() -> None:
  server = ThreadingHTTPServer(("0.0.0.0", PORT), GameHandler)
  server.daemon_threads = True
  print(f"Equation Traffic Light server listening on http://0.0.0.0:{PORT}", flush=True)
  server.serve_forever()


if __name__ == "__main__":
  main()
