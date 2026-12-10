# PRISM VAULT — Shared Specification (Local-Only vs. Hybrid)

Both tracks (**Local-Only** and **Hybrid**) MUST build the exact same game against this specification and pass the shared deterministic verifier (`tools/verifier.mjs`).

---

## 1. Deliverables (per track directory)

Inside your track directory (`runs/local-only/` or `runs/hybrid/`), create a self-contained browser game (no build step required — pure HTML/CSS/ES modules):

1. `levels.json` — All **15 playable levels** across 3 chapters following the exact schema below.
2. `index.html` — Playable browser game with:
   - Neon tactical Canvas/SVG renderer with smooth animations, laser beams, patrol indicators, and crisp visual clarity.
   - Keyboard controls: Arrow keys / `WASD` to move, `Space` to Wait 1 turn, `Z` to Undo, `R` to Restart level.
   - Procedural Web Audio SFX (subtle, toggleable mute button — zero external asset files).
   - HUD: Chapter & Level title, move count vs. optimal Par, Undo / Restart / Level Select drawer, atmospheric hint toggle.
   - **"Watch AI Solution" button** that animates the verified optimal move sequence (loaded from `levels.json` or verifier output) live on the board.
   - Clean, responsive layout that also works cleanly inside an `<iframe>` on the side-by-side comparison dashboard.

---

## 2. Deterministic Game Rules (Must Match `tools/verifier.mjs`)

### Grid Tiles
- `.` — Floor
- `#` — Wall (impassable, blocks lasers & drone vision)
- `S` — Player Start (exactly one per level)
- `E` — Vault Exit (exactly one per level)
- `K` — Data Key (0 to 3 per level; stepping on it collects it)
- `B` — Pushable Crate (blocks lasers, blocks drone movement & vision, depresses pressure plates, can be pushed through portals)
- `P` — Pressure Plate (active when Player or Crate stands on it)
- `G` — Energy Gate (passable ONLY when ALL `P` plates are depressed AND ALL `R` laser receivers are struck by a laser beam; closed gates block movement, crates, lasers, and drones)
- `/` and `\` — Rotatable Mirrors (reflect lasers 90 degrees; stepping INTO a mirror tile rotates it `/` <-> `\` in-place, spending 1 turn without moving the player)
- `R` — Laser Receiver (solid tile; activated when struck by a laser beam)
- `1`, `2` — Paired Portals (if `1` is used, there must be exactly two `1` tiles; same for `2`)

### Dynamic Entities (in JSON arrays per level)
- `emitters`: `[{ "x": col, "y": row, "dir": "N"|"S"|"E"|"W" }]`
  - Emitters sit on solid walls `#` (or emitter tiles) and project a beam starting at the adjacent tile in `dir`.
  - Beams propagate straight through `.`, `S`, `E`, `K`, `P`, `1`, `2`, and OPEN `G`.
  - Beams reflect 90° on `/` (`N<->E`, `S<->W`) and `\` (`N<->W`, `S<->E`), with loop protection.
  - Beams stop at `#`, `B`, CLOSED `G`, and `R` (lighting up `R`).
  - Note: Gate state (`G` open/closed) is recomputed iteratively to a fixed point after plates and lasers settle (max 4 passes).
- `drones`: `[{ "path": [[x0,y0], [x1,y1], ...], "mode": "loop"|"pingpong" }]`
  - Each drone starts at `path[0]` facing toward `path[1]`.
  - At the end of every turn, each drone tries to move to its next path tile. If that tile is blocked by a Crate `B` or CLOSED Gate `G`, the drone stays in place for that turn (still facing the blocked tile).
  - **Capture / Zap:** The player loses immediately if:
    1. A laser beam hits the player's tile after the turn resolves, OR
    2. A drone moves onto the player's tile (or swaps tiles with the player on that turn), OR
    3. The player is standing on the tile 1 step directly ahead of a drone's current facing direction (unobstructed by `#`, `B`, or CLOSED `G`).

### Turn Resolution Order
1. Player performs one action: `U`, `D`, `L`, `R`, or `W` (Wait).
   - If target tile is `/` or `\`: flip mirror orientation in-place; player stays on current tile.
   - If target tile has Crate `B`: push crate 1 tile in same direction (if destination is open floor/plate/open-gate/portal; if destination is a portal `1`/`2`, crate teleports to twin portal if twin has no crate/wall/closed-gate/mirror/receiver). Player moves into crate's former tile.
   - If target tile is walkable (not `#`, not CLOSED `G`, not `R`): player moves there. If it is a portal `1`/`2` and the twin portal has no crate, player teleports to the twin portal.
   - Collect Key `K` if standing on an uncollected key.
2. Recompute Plates (`P`), Lasers, Receivers (`R`), and Gates (`G`) to fixed point.
3. Advance all Patrol Drones 1 step along their paths (respecting Crate/Closed-Gate blocks).
4. Recompute Lasers/Gates (in case anything changed) and check lethality (laser hit or drone collision/swap/1-tile frontal vision).
5. Check victory: Player is alive, standing on `E`, and all `K` keys collected.

---

## 3. Level JSON Schema (`levels.json`)

```json
{
  "game": "PRISM VAULT",
  "version": 1,
  "levels": [
    {
      "id": 1,
      "chapter": 1,
      "title": "First Contact",
      "hint": "Push the crate onto the pressure plate to unlock the vault gate.",
      "grid": [
        "#########",
        "#S..B..P#",
        "####.####",
        "#...G..E#",
        "#########"
      ],
      "emitters": [],
      "drones": [],
      "solution": ["R", "R", "R", "R", "R", "L", "L", "D", "D", "R", "R", "R"]
    }
  ]
}
```

- Grid dimensions: width `7..13`, height `5..11`.
- Coordinates: `x` = column (`0` left), `y` = row (`0` top).
- `solution` is optional in drafts; the verifier computes the exact shortest `solution` and checks it.

---

## 4. Three-Chapter Campaign & Verification Bar (`tools/verifier.mjs`)

1. **Chapter 1 (Levels 1–5) — Spatial Vaults:** Crates (`B`), Pressure Plates (`P`), Gates (`G`), and Keys (`K`).
   - Target optimal par windows: L1 `5–10`, L2 `7–13`, L3 `9–16`, L4 `11–20`, L5 `13–24`.
   - Mechanic requirement: optimal solution must push at least one crate and open a gate via plate(s).
2. **Chapter 2 (Levels 6–10) — Optics & Portals:** Adds Lasers (`emitters`), Rotatable Mirrors (`/` `\`), Receivers (`R`), and Portals (`1`/`2`).
   - Target optimal par windows: L6 `7–14`, L7 `9–17`, L8 `11–21`, L9 `13–25`, L10 `15–28`.
   - Mechanic requirement: optimal solution must rotate a mirror OR traverse a portal AND use laser optics (shielding or receiver activation).
3. **Chapter 3 (Levels 11–15) — Patrol Synthesis:** Adds Patrol Drones (`drones`) combined with earlier mechanics.
   - Target optimal par windows: L11 `9–17`, L12 `11–21`, L13 `13–25`, L14 `16–30`, L15 `18–36`.
   - Mechanic requirement: optimal solution must actively interact with patrolling drone(s) (come within 2 tiles of a drone or block one with a crate) AND use at least one Ch1/Ch2 mechanic.

### Anti-Cheese Checks (All 15 Levels)
- **Provably solvable** via exact BFS (`tools/verifier.mjs`).
- **Non-trivial path:** `min_moves >= manhattan(S, E) + 2` (cannot just walk directly to the exit).
- **Random/Greedy bot failure:** 50 stochastic greedy-exploratory rollouts must have win rate `<= 25%` (`<= 45%` on Level 1 tutorial).
- **Smooth difficulty ramp:** Average par strictly increases from Chapter 1 → Chapter 2 → Chapter 3.
