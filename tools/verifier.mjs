#!/usr/bin/env node
/**
 * PRISM VAULT — Shared Deterministic Engine, Exact BFS Solver & Level Grader
 *
 * Used identically by Local-Only and Hybrid tracks to prove solvability,
 * compute optimal Par, verify anti-cheese / mechanic usage, and score campaigns.
 *
 * CLI:
 *   node tools/verifier.mjs <levels.json> [--level N] [--json] [--write-solutions]
 */

import fs from "node:fs";
import path from "node:path";

const DIRS = {
  U: [0, -1],
  D: [0, 1],
  L: [-1, 0],
  R: [1, 0],
  W: [0, 0],
};

const COMPASS = {
  N: [0, -1],
  S: [0, 1],
  E: [1, 0],
  W: [-1, 0],
};

const REFLECT_SLASH = { N: "E", E: "N", S: "W", W: "S" };      // '/'
const REFLECT_BACKSLASH = { N: "W", W: "N", S: "E", E: "S" };  // '\'

export const LEVEL_TARGETS = {
  1:  { chapter: 1, minPar: 5,  maxPar: 10, maxBotWinRate: 0.45 },
  2:  { chapter: 1, minPar: 7,  maxPar: 13, maxBotWinRate: 0.25 },
  3:  { chapter: 1, minPar: 9,  maxPar: 16, maxBotWinRate: 0.25 },
  4:  { chapter: 1, minPar: 11, maxPar: 20, maxBotWinRate: 0.25 },
  5:  { chapter: 1, minPar: 13, maxPar: 24, maxBotWinRate: 0.25 },
  6:  { chapter: 2, minPar: 7,  maxPar: 14, maxBotWinRate: 0.25 },
  7:  { chapter: 2, minPar: 9,  maxPar: 17, maxBotWinRate: 0.25 },
  8:  { chapter: 2, minPar: 11, maxPar: 21, maxBotWinRate: 0.25 },
  9:  { chapter: 2, minPar: 13, maxPar: 25, maxBotWinRate: 0.25 },
  10: { chapter: 2, minPar: 15, maxPar: 28, maxBotWinRate: 0.25 },
  11: { chapter: 3, minPar: 9,  maxPar: 17, maxBotWinRate: 0.25 },
  12: { chapter: 3, minPar: 11, maxPar: 21, maxBotWinRate: 0.25 },
  13: { chapter: 3, minPar: 13, maxPar: 25, maxBotWinRate: 0.25 },
  14: { chapter: 3, minPar: 16, maxPar: 30, maxBotWinRate: 0.25 },
  15: { chapter: 3, minPar: 18, maxPar: 36, maxBotWinRate: 0.25 },
};

const VALID_CHARS = new Set([".", "#", "S", "E", "K", "B", "P", "G", "/", "\\", "R", "1", "2"]);

function keyOf(x, y) {
  return `${x},${y}`;
}

function manhattan(ax, ay, bx, by) {
  return Math.abs(ax - bx) + Math.abs(ay - by);
}

export function parseLevel(raw) {
  const errors = [];
  if (!raw || typeof raw !== "object") {
    return { valid: false, errors: ["Level is not an object"] };
  }
  const { id, chapter, title, grid } = raw;
  if (!Array.isArray(grid) || grid.length < 5 || grid.length > 11) {
    return { valid: false, errors: [`Grid height must be 5..11 (got ${Array.isArray(grid) ? grid.length : "non-array"})`] };
  }
  const height = grid.length;
  const width = typeof grid[0] === "string" ? grid[0].length : 0;
  if (width < 7 || width > 13) {
    errors.push(`Grid width must be 7..13 (got ${width})`);
  }

  const staticGrid = [];
  let start = null;
  let exit = null;
  const keys = [];
  const crates = [];
  const plates = [];
  const gates = [];
  const mirrors = [];
  const receivers = [];
  const portalMap = { "1": [], "2": [] };

  for (let y = 0; y < height; y++) {
    const row = grid[y];
    if (typeof row !== "string" || row.length !== width) {
      errors.push(`Row ${y} length mismatch (expected ${width}, got ${typeof row === "string" ? row.length : typeof row})`);
      continue;
    }
    const staticRow = [];
    for (let x = 0; x < width; x++) {
      const ch = row[x];
      if (!VALID_CHARS.has(ch)) {
        errors.push(`Invalid tile '${ch}' at (${x},${y})`);
        staticRow.push(".");
        continue;
      }
      if (ch === "S") {
        if (start) errors.push(`Multiple start 'S' tiles (also at ${x},${y})`);
        start = [x, y];
        staticRow.push(".");
      } else if (ch === "E") {
        if (exit) errors.push(`Multiple exit 'E' tiles (also at ${x},${y})`);
        exit = [x, y];
        staticRow.push("E");
      } else if (ch === "K") {
        keys.push([x, y]);
        staticRow.push(".");
      } else if (ch === "B") {
        crates.push([x, y]);
        staticRow.push(".");
      } else if (ch === "P") {
        plates.push([x, y]);
        staticRow.push("P");
      } else if (ch === "G") {
        gates.push([x, y]);
        staticRow.push("G");
      } else if (ch === "/" || ch === "\\") {
        mirrors.push({ x, y, initial: ch === "/" ? 0 : 1 });
        staticRow.push("M");
      } else if (ch === "R") {
        receivers.push([x, y]);
        staticRow.push("R");
      } else if (ch === "1" || ch === "2") {
        portalMap[ch].push([x, y]);
        staticRow.push(ch);
      } else {
        staticRow.push(ch);
      }
    }
    staticGrid.push(staticRow);
  }

  if (!start) errors.push("Missing start 'S' tile");
  if (!exit) errors.push("Missing exit 'E' tile");
  if (keys.length > 3) errors.push(`At most 3 keys allowed (got ${keys.length})`);
  if (crates.length > 4) errors.push(`At most 4 crates allowed for tractable state space (got ${crates.length})`);
  if (mirrors.length > 5) errors.push(`At most 5 mirrors allowed (got ${mirrors.length})`);

  const portals = new Map();
  for (const sym of ["1", "2"]) {
    const pts = portalMap[sym];
    if (pts.length !== 0 && pts.length !== 2) {
      errors.push(`Portal '${sym}' must appear 0 or 2 times (got ${pts.length})`);
    } else if (pts.length === 2) {
      portals.set(keyOf(pts[0][0], pts[0][1]), pts[1]);
      portals.set(keyOf(pts[1][0], pts[1][1]), pts[0]);
    }
  }

  const emitters = [];
  const emitterSet = new Set();
  for (const [i, e] of (raw.emitters || []).entries()) {
    if (!e || typeof e.x !== "number" || typeof e.y !== "number" || !COMPASS[e.dir]) {
      errors.push(`Emitter ${i} invalid: ${JSON.stringify(e)}`);
      continue;
    }
    if (e.x < 0 || e.x >= width || e.y < 0 || e.y >= height) {
      errors.push(`Emitter ${i} out of bounds: (${e.x},${e.y})`);
      continue;
    }
    emitters.push({ x: e.x, y: e.y, dir: e.dir });
    emitterSet.add(keyOf(e.x, e.y));
  }

  const drones = [];
  for (const [i, d] of (raw.drones || []).entries()) {
    if (!d || !Array.isArray(d.path) || d.path.length < 2) {
      errors.push(`Drone ${i} needs a path of length >= 2`);
      continue;
    }
    const mode = d.mode === "loop" ? "loop" : "pingpong";
    let pathOk = true;
    for (let k = 0; k < d.path.length; k++) {
      const pt = d.path[k];
      if (!Array.isArray(pt) || pt.length !== 2) {
        errors.push(`Drone ${i} path[${k}] invalid`);
        pathOk = false;
        break;
      }
      const [dx, dy] = pt;
      if (dx < 0 || dx >= width || dy < 0 || dy >= height) {
        errors.push(`Drone ${i} path[${k}] out of bounds (${dx},${dy})`);
        pathOk = false;
        break;
      }
      const tile = staticGrid[dy]?.[dx];
      if (tile === "#" || tile === "M" || tile === "R" || emitterSet.has(keyOf(dx, dy))) {
        errors.push(`Drone ${i} path[${k}] sits on solid tile '${tile}' at (${dx},${dy})`);
        pathOk = false;
        break;
      }
      if (k > 0) {
        const [px, py] = d.path[k - 1];
        if (manhattan(px, py, dx, dy) !== 1) {
          errors.push(`Drone ${i} path[${k - 1}]->[${k}] is not orthogonally adjacent`);
          pathOk = false;
          break;
        }
      }
    }
    if (pathOk && mode === "loop") {
      const first = d.path[0];
      const last = d.path[d.path.length - 1];
      if (manhattan(first[0], first[1], last[0], last[1]) !== 1) {
        errors.push(`Drone ${i} loop path end (${last}) is not adjacent to start (${first})`);
        pathOk = false;
      }
    }
    if (pathOk) {
      drones.push({ path: d.path, mode });
    }
  }
  if (drones.length > 3) {
    errors.push(`At most 3 drones allowed (got ${drones.length})`);
  }

  if (errors.length > 0) {
    return { valid: false, errors };
  }

  const mirrorIndex = new Map();
  mirrors.forEach((m, idx) => mirrorIndex.set(keyOf(m.x, m.y), idx));

  const keyIndex = new Map();
  keys.forEach((k, idx) => keyIndex.set(keyOf(k[0], k[1]), idx));

  const receiverSet = new Set(receivers.map((r) => keyOf(r[0], r[1])));

  return {
    valid: true,
    errors: [],
    id: id ?? 0,
    chapter: chapter ?? 1,
    title: title ?? `Level ${id ?? "?"}`,
    hint: raw.hint ?? "",
    width,
    height,
    staticGrid,
    start,
    exit,
    keys,
    keyIndex,
    allKeysMask: (1 << keys.length) - 1,
    crates,
    plates,
    gates,
    mirrors,
    mirrorIndex,
    receivers,
    receiverSet,
    portals,
    emitters,
    emitterSet,
    drones,
  };
}

export function initialState(level) {
  let mirrorsMask = 0;
  for (let i = 0; i < level.mirrors.length; i++) {
    if (level.mirrors[i].initial === 1) mirrorsMask |= (1 << i);
  }
  return {
    px: level.start[0],
    py: level.start[1],
    crates: level.crates.map(([x, y]) => [x, y]),
    mirrorsMask,
    keysMask: 0,
    drones: level.drones.map(() => ({ idx: 0, dir: 1 })),
  };
}

function nextDroneStep(droneDef, dState) {
  const n = droneDef.path.length;
  if (droneDef.mode === "loop") {
    return { nextIdx: (dState.idx + 1) % n, nextDir: 1 };
  }
  // pingpong
  let nextIdx = dState.idx + dState.dir;
  let nextDir = dState.dir;
  if (nextIdx >= n) {
    nextDir = -1;
    nextIdx = n - 2;
  } else if (nextIdx < 0) {
    nextDir = 1;
    nextIdx = 1;
  }
  return { nextIdx, nextDir };
}

export function computeEnvironment(level, state) {
  const crateSet = new Set(state.crates.map(([x, y]) => keyOf(x, y)));
  const allPlates = level.plates.every(
    ([x, y]) => (state.px === x && state.py === y) || crateSet.has(keyOf(x, y))
  );

  let gatesOpen = level.receivers.length === 0 ? allPlates : false;
  let laserHazards = new Set();
  let litReceivers = new Set();
  let crateShieldedBeam = false;
  let beams = [];

  for (let pass = 0; pass < 4; pass++) {
    laserHazards = new Set();
    litReceivers = new Set();
    crateShieldedBeam = false;
    beams = [];

    for (const em of level.emitters) {
      let dir = em.dir;
      let [dx, dy] = COMPASS[dir];
      let x = em.x + dx;
      let y = em.y + dy;
      const visited = new Set();
      const segs = [[em.x, em.y]];

      while (x >= 0 && x < level.width && y >= 0 && y < level.height) {
        const visitKey = `${x},${y},${dir}`;
        if (visited.has(visitKey)) break;
        visited.add(visitKey);

        const k = keyOf(x, y);
        const tile = level.staticGrid[y][x];
        if (tile === "#" || level.emitterSet.has(k)) break;
        if (crateSet.has(k)) {
          crateShieldedBeam = true;
          break;
        }
        if (tile === "G" && !gatesOpen) break;

        segs.push([x, y]);

        if (tile === "R") {
          litReceivers.add(k);
          break;
        }
        if (tile === "M") {
          const mIdx = level.mirrorIndex.get(k);
          const isBackslash = ((state.mirrorsMask >> mIdx) & 1) === 1;
          dir = isBackslash ? REFLECT_BACKSLASH[dir] : REFLECT_SLASH[dir];
          [dx, dy] = COMPASS[dir];
          x += dx;
          y += dy;
          continue;
        }

        laserHazards.add(k);
        x += dx;
        y += dy;
      }
      beams.push(segs);
    }

    const allReceivers = level.receivers.every(([x, y]) => litReceivers.has(keyOf(x, y)));
    const nextOpen = allPlates && allReceivers;
    if (nextOpen === gatesOpen) break;
    gatesOpen = nextOpen;
  }

  return { gatesOpen, laserHazards, litReceivers, crateShieldedBeam, beams, crateSet };
}

function isPlayerCaughtByDrones(level, state, env, prevPx, prevPy, prevDronePos) {
  for (let i = 0; i < level.drones.length; i++) {
    const def = level.drones[i];
    const ds = state.drones[i];
    const [dx, dy] = def.path[ds.idx];
    // Same tile collision
    if (dx === state.px && dy === state.py) return true;
    // Swap collision
    if (prevDronePos) {
      const [pdx, pdy] = prevDronePos[i];
      if (pdx === state.px && pdy === state.py && dx === prevPx && dy === prevPy) return true;
    }
    // 1-tile frontal vision along next step of path
    const { nextIdx } = nextDroneStep(def, ds);
    const [fx, fy] = def.path[nextIdx];
    const fk = keyOf(fx, fy);
    const fTile = level.staticGrid[fy][fx];
    const blocked = fTile === "#" || env.crateSet.has(fk) || (fTile === "G" && !env.gatesOpen);
    if (!blocked && fx === state.px && fy === state.py) return true;
  }
  return false;
}

export function isInitialStateDead(level, state) {
  const env = computeEnvironment(level, state);
  if (env.laserHazards.has(keyOf(state.px, state.py))) return "Player starts inside a laser beam";
  if (isPlayerCaughtByDrones(level, state, env, state.px, state.py, null)) return "Player starts inside drone collision/vision";
  return null;
}

export function stepState(level, state, action) {
  const delta = DIRS[action];
  if (!delta) return null;
  const [adx, ady] = delta;

  const preEnv = computeEnvironment(level, state);
  const prevPx = state.px;
  const prevPy = state.py;
  let npx = state.px;
  let npy = state.py;
  const crates = state.crates.map(([x, y]) => [x, y]);
  let mirrorsMask = state.mirrorsMask;
  let keysMask = state.keysMask;

  let pushedCrate = false;
  let rotatedMirror = false;
  let usedPortal = false;
  let blockedDrone = false;

  if (action !== "W") {
    const tx = state.px + adx;
    const ty = state.py + ady;
    if (tx < 0 || tx >= level.width || ty < 0 || ty >= level.height) return null;
    const tk = keyOf(tx, ty);
    const tile = level.staticGrid[ty][tx];

    if (tile === "#" || tile === "R" || level.emitterSet.has(tk)) return null;
    if (tile === "G" && !preEnv.gatesOpen) return null;

    if (tile === "M") {
      const mIdx = level.mirrorIndex.get(tk);
      mirrorsMask ^= (1 << mIdx);
      rotatedMirror = true;
    } else {
      const crateIdx = crates.findIndex(([cx, cy]) => cx === tx && cy === ty);
      if (crateIdx !== -1) {
        const cx2 = tx + adx;
        const cy2 = ty + ady;
        if (cx2 < 0 || cx2 >= level.width || cy2 < 0 || cy2 >= level.height) return null;
        const ck2 = keyOf(cx2, cy2);
        const destTile = level.staticGrid[cy2][cx2];
        if (destTile === "#" || destTile === "R" || destTile === "M" || level.emitterSet.has(ck2)) return null;
        if (destTile === "G" && !preEnv.gatesOpen) return null;
        if (crates.some(([cx, cy]) => cx === cx2 && cy === cy2)) return null;

        let finalCx = cx2;
        let finalCy = cy2;
        if (destTile === "1" || destTile === "2") {
          const twin = level.portals.get(ck2);
          if (twin) {
            const twinBlocked = crates.some(([cx, cy]) => cx === twin[0] && cy === twin[1]);
            if (twinBlocked) return null;
            finalCx = twin[0];
            finalCy = twin[1];
            usedPortal = true;
          }
        }
        crates[crateIdx] = [finalCx, finalCy];
        npx = tx;
        npy = ty;
        pushedCrate = true;
      } else {
        npx = tx;
        npy = ty;
        if (tile === "1" || tile === "2") {
          const twin = level.portals.get(tk);
          if (twin) {
            const twinBlocked = crates.some(([cx, cy]) => cx === twin[0] && cy === twin[1]);
            if (!twinBlocked) {
              npx = twin[0];
              npy = twin[1];
              usedPortal = true;
            }
          }
        }
      }
    }
  }

  // Collect key if present
  const pk = keyOf(npx, npy);
  if (level.keyIndex.has(pk)) {
    keysMask |= (1 << level.keyIndex.get(pk));
  }

  // Mid-turn env for drone blocking check
  const midState = { px: npx, py: npy, crates, mirrorsMask, keysMask, drones: state.drones };
  const midEnv = computeEnvironment(level, midState);

  // Advance drones
  const prevDronePos = state.drones.map((ds, i) => level.drones[i].path[ds.idx]);
  const nextDrones = state.drones.map((ds, i) => {
    const def = level.drones[i];
    const { nextIdx, nextDir } = nextDroneStep(def, ds);
    const [nx, ny] = def.path[nextIdx];
    const nk = keyOf(nx, ny);
    const nTile = level.staticGrid[ny][nx];
    const blocked = midEnv.crateSet.has(nk) || (nTile === "G" && !midEnv.gatesOpen);
    if (blocked) {
      blockedDrone = true;
      return { idx: ds.idx, dir: ds.dir };
    }
    return { idx: nextIdx, dir: nextDir };
  });

  const nextState = {
    px: npx,
    py: npy,
    crates,
    mirrorsMask,
    keysMask,
    drones: nextDrones,
  };

  const postEnv = computeEnvironment(level, nextState);
  if (postEnv.laserHazards.has(keyOf(npx, npy))) return null;
  if (isPlayerCaughtByDrones(level, nextState, postEnv, prevPx, prevPy, prevDronePos)) return null;

  const won = npx === level.exit[0] && npy === level.exit[1] && keysMask === level.allKeysMask;

  return {
    state: nextState,
    env: postEnv,
    won,
    meta: {
      pushedCrate,
      rotatedMirror,
      usedPortal,
      blockedDrone,
      waited: action === "W",
      gatesOpen: postEnv.gatesOpen,
      prevGatesOpen: preEnv.gatesOpen,
      litReceiversCount: postEnv.litReceivers.size,
      crateShieldedBeam: postEnv.crateShieldedBeam,
    },
  };
}

function encodeState(state) {
  const cratesSorted = state.crates
    .map(([x, y]) => x * 16 + y)
    .sort((a, b) => a - b)
    .join(",");
  const dronesStr = state.drones.map((d) => `${d.idx}:${d.dir}`).join(",");
  return `${state.px},${state.py}|${cratesSorted}|${state.mirrorsMask}|${state.keysMask}|${dronesStr}`;
}

export function solveLevel(level, maxStates = 200000) {
  const start = initialState(level);
  const initErr = isInitialStateDead(level, start);
  if (initErr) {
    return { solvable: false, reason: initErr, visitedStates: 1 };
  }

  const startKey = encodeState(start);
  const visited = new Set([startKey]);
  const queue = [{ state: start, actions: [] }];
  let head = 0;

  const actionOrder = level.drones.length > 0 ? ["U", "D", "L", "R", "W"] : ["U", "D", "L", "R"];

  while (head < queue.length) {
    const cur = queue[head++];
    if (cur.actions.length >= 45) continue;

    for (const act of actionOrder) {
      const res = stepState(level, cur.state, act);
      if (!res) continue;
      const nextActions = cur.actions.concat(act);
      if (res.won) {
        const stats = analyzeSolution(level, nextActions);
        return {
          solvable: true,
          minMoves: nextActions.length,
          solution: nextActions,
          visitedStates: visited.size,
          stats,
        };
      }
      const sk = encodeState(res.state);
      if (!visited.has(sk)) {
        visited.add(sk);
        if (visited.size > maxStates) {
          return {
            solvable: false,
            reason: `Exceeded BFS state budget (${maxStates} states) without finding solution`,
            visitedStates: visited.size,
          };
        }
        queue.push({ state: res.state, actions: nextActions });
      }
    }
  }

  return {
    solvable: false,
    reason: `Exhausted all ${visited.size} reachable states — no path to exit`,
    visitedStates: visited.size,
  };
}

function analyzeSolution(level, actions) {
  let state = initialState(level);
  let cratePushes = 0;
  let mirrorRotations = 0;
  let portalUses = 0;
  let waitTurns = 0;
  let gatesOpened = false;
  let receiversLit = false;
  let laserShieldedSteps = 0;
  let droneBlocks = 0;
  let droneMinDist = Infinity;

  const checkDroneDist = (st) => {
    for (let i = 0; i < level.drones.length; i++) {
      const [dx, dy] = level.drones[i].path[st.drones[i].idx];
      droneMinDist = Math.min(droneMinDist, manhattan(st.px, st.py, dx, dy));
    }
  };
  checkDroneDist(state);

  for (const act of actions) {
    const res = stepState(level, state, act);
    if (!res) break;
    if (res.meta.pushedCrate) cratePushes++;
    if (res.meta.rotatedMirror) mirrorRotations++;
    if (res.meta.usedPortal) portalUses++;
    if (res.meta.waited) waitTurns++;
    if (!res.meta.prevGatesOpen && res.meta.gatesOpen) gatesOpened = true;
    if (res.meta.litReceiversCount > 0) receiversLit = true;
    if (res.meta.crateShieldedBeam) laserShieldedSteps++;
    if (res.meta.blockedDrone) droneBlocks++;
    state = res.state;
    checkDroneDist(state);
  }

  return {
    cratePushes,
    mirrorRotations,
    portalUses,
    waitTurns,
    gatesOpened,
    receiversLit,
    laserShieldedSteps,
    droneBlocks,
    droneMinDist: Number.isFinite(droneMinDist) ? droneMinDist : null,
  };
}

function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function runAntiCheeseBots(level, minMoves, numBots = 50) {
  const rng = mulberry32(1337 + level.id * 97);
  const maxSteps = Math.max(20, minMoves * 2);
  const actions = level.drones.length > 0 ? ["U", "D", "L", "R", "W"] : ["U", "D", "L", "R"];
  let wins = 0;

  for (let b = 0; b < numBots; b++) {
    let state = initialState(level);
    for (let s = 0; s < maxSteps; s++) {
      const candidates = [];
      for (const act of actions) {
        const res = stepState(level, state, act);
        if (res) candidates.push({ act, res });
      }
      if (candidates.length === 0) break;

      // Pick target: nearest uncollected key or exit
      let target = level.exit;
      let bestKeyDist = Infinity;
      for (let k = 0; k < level.keys.length; k++) {
        if (((state.keysMask >> k) & 1) === 0) {
          const d = manhattan(state.px, state.py, level.keys[k][0], level.keys[k][1]);
          if (d < bestKeyDist) {
            bestKeyDist = d;
            target = level.keys[k];
          }
        }
      }

      let chosen;
      if (rng() < 0.65) {
        candidates.sort(
          (a, b2) =>
            manhattan(a.res.state.px, a.res.state.py, target[0], target[1]) -
            manhattan(b2.res.state.px, b2.res.state.py, target[0], target[1])
        );
        chosen = candidates[0];
      } else {
        chosen = candidates[Math.floor(rng() * candidates.length)];
      }

      if (chosen.res.won) {
        wins++;
        break;
      }
      state = chosen.res.state;
    }
  }

  return { bots: numBots, wins, winRate: wins / numBots };
}

export function gradeLevel(rawLevel) {
  const parsed = parseLevel(rawLevel);
  const id = rawLevel?.id ?? 0;
  const target = LEVEL_TARGETS[id] || {
    chapter: rawLevel?.chapter ?? 1,
    minPar: 6,
    maxPar: 24,
    maxBotWinRate: 0.25,
  };

  if (!parsed.valid) {
    return {
      id,
      chapter: target.chapter,
      title: rawLevel?.title ?? `Level ${id}`,
      passed: false,
      solvable: false,
      score: 0,
      failures: parsed.errors,
      warnings: [],
    };
  }

  const solve = solveLevel(parsed);
  if (!solve.solvable) {
    return {
      id: parsed.id,
      chapter: target.chapter,
      title: parsed.title,
      passed: false,
      solvable: false,
      score: 10,
      visitedStates: solve.visitedStates,
      failures: [solve.reason],
      warnings: [],
    };
  }

  const failures = [];
  const warnings = [];
  let score = 45; // Base points for valid + provably solvable

  const minMoves = solve.minMoves;
  const directDist = manhattan(parsed.start[0], parsed.start[1], parsed.exit[0], parsed.exit[1]);

  // 1. Par window check (20 pts)
  if (minMoves >= target.minPar && minMoves <= target.maxPar) {
    score += 20;
  } else if (minMoves < target.minPar) {
    failures.push(`Too short/easy: optimal par ${minMoves} < target min ${target.minPar}`);
    score += Math.max(0, 20 - (target.minPar - minMoves) * 4);
  } else {
    warnings.push(`Longer than target par: ${minMoves} > ${target.maxPar}`);
    score += 12;
  }

  // 2. Non-trivial detour vs Manhattan distance (10 pts)
  if (minMoves >= directDist + 2) {
    score += 10;
  } else {
    failures.push(`Direct-walk cheese: optimal par ${minMoves} is too close to Manhattan distance ${directDist} (need >= ${directDist + 2})`);
  }

  // 3. Anti-cheese stochastic bot check (10 pts)
  const botCheck = runAntiCheeseBots(parsed, minMoves, 50);
  if (botCheck.winRate <= target.maxBotWinRate) {
    score += 10;
  } else {
    failures.push(
      `Anti-cheese failed: greedy/random bots won ${(botCheck.winRate * 100).toFixed(0)}% of runs (limit ${(target.maxBotWinRate * 100).toFixed(0)}%)`
    );
  }

  // 4. Chapter mechanic utilization (15 pts)
  const st = solve.stats;
  if (target.chapter === 1) {
    const ok = st.cratePushes >= 1 && (st.gatesOpened || parsed.gates.length === 0) && parsed.plates.length >= 1 && parsed.gates.length >= 1;
    if (ok) {
      score += 15;
    } else {
      failures.push(
        `Chapter 1 mechanic check failed: optimal solution must push a crate (${st.cratePushes}) and open a gate (${st.gatesOpened}) using plates (${parsed.plates.length}) & gates (${parsed.gates.length})`
      );
    }
  } else if (target.chapter === 2) {
    const hasOptics = parsed.emitters.length >= 1 && (st.receiversLit || st.laserShieldedSteps >= 1);
    const hasMirrorOrPortal = st.mirrorRotations >= 1 || st.portalUses >= 1;
    if (hasOptics && hasMirrorOrPortal) {
      score += 15;
    } else {
      failures.push(
        `Chapter 2 mechanic check failed: need laser optics used (emitters=${parsed.emitters.length}, receiversLit=${st.receiversLit}, shieldedSteps=${st.laserShieldedSteps}) AND mirror rotation (${st.mirrorRotations}) or portal traversal (${st.portalUses})`
      );
    }
  } else if (target.chapter === 3) {
    const droneActive =
      parsed.drones.length >= 1 &&
      ((st.droneMinDist !== null && st.droneMinDist <= 2) || st.droneBlocks >= 1);
    const earlierMech =
      st.cratePushes >= 1 || st.mirrorRotations >= 1 || st.portalUses >= 1 || st.receiversLit || st.gatesOpened;
    if (droneActive && earlierMech) {
      score += 15;
    } else {
      failures.push(
        `Chapter 3 mechanic check failed: need active drone interaction (drones=${parsed.drones.length}, minDist=${st.droneMinDist}, blocks=${st.droneBlocks}) AND at least one Ch1/Ch2 mechanic used`
      );
    }
  }

  const passed = failures.length === 0;
  return {
    id: parsed.id,
    chapter: target.chapter,
    title: parsed.title,
    passed,
    solvable: true,
    score: Math.min(100, Math.round(score)),
    minMoves,
    targetPar: [target.minPar, target.maxPar],
    directDist,
    botWinRate: botCheck.winRate,
    visitedStates: solve.visitedStates,
    stats: st,
    solution: solve.solution,
    failures,
    warnings,
  };
}

export function verifyCampaign(data, onlyLevelId = null) {
  const levels = Array.isArray(data?.levels) ? data.levels : [];
  const selected = onlyLevelId != null ? levels.filter((l) => l.id === onlyLevelId) : levels;
  const results = selected.map((lvl) => gradeLevel(lvl));

  const solvableCount = results.filter((r) => r.solvable).length;
  const passedCount = results.filter((r) => r.passed).length;
  const avgScore = results.length ? results.reduce((a, r) => a + r.score, 0) / results.length : 0;
  const avgPar = solvableCount
    ? results.filter((r) => r.solvable).reduce((a, r) => a + r.minMoves, 0) / solvableCount
    : 0;

  // Chapter average par ramp check
  const chapterAvgPar = {};
  for (const ch of [1, 2, 3]) {
    const chRes = results.filter((r) => r.chapter === ch && r.solvable);
    chapterAvgPar[ch] = chRes.length ? chRes.reduce((a, r) => a + r.minMoves, 0) / chRes.length : 0;
  }
  const smoothRamp =
    onlyLevelId != null
      ? true
      : chapterAvgPar[1] > 0 && chapterAvgPar[2] >= chapterAvgPar[1] && chapterAvgPar[3] >= chapterAvgPar[2];

  // Overall campaign score (out of 100)
  const expectedTotal = onlyLevelId != null ? 1 : 15;
  const completenessRatio = Math.min(1, results.length / expectedTotal);
  const campaignScore = Math.round(avgScore * completenessRatio * (smoothRamp ? 1 : 0.92));

  return {
    totalLevels: results.length,
    expectedLevels: expectedTotal,
    solvableCount,
    passedCount,
    avgScore: Number(avgScore.toFixed(1)),
    avgPar: Number(avgPar.toFixed(1)),
    chapterAvgPar: {
      1: Number((chapterAvgPar[1] || 0).toFixed(1)),
      2: Number((chapterAvgPar[2] || 0).toFixed(1)),
      3: Number((chapterAvgPar[3] || 0).toFixed(1)),
    },
    smoothRamp,
    campaignScore,
    levels: results,
  };
}

// --- CLI Entrypoint ---
const isMain = process.argv[1] && path.resolve(process.argv[1]) === path.resolve(new URL(import.meta.url).pathname);
if (isMain) {
  const args = process.argv.slice(2);
  if (args.length === 0 || args.includes("--help") || args.includes("-h")) {
    console.log("Usage: node tools/verifier.mjs <levels.json> [--level N] [--json] [--write-solutions]");
    process.exit(0);
  }

  const filePath = args[0];
  const asJson = args.includes("--json");
  const writeSolutions = args.includes("--write-solutions");
  const levelFlagIdx = args.indexOf("--level");
  const onlyLevel = levelFlagIdx !== -1 ? Number(args[levelFlagIdx + 1]) : null;

  const rawText = fs.readFileSync(filePath, "utf8");
  const data = JSON.parse(rawText);
  const report = verifyCampaign(data, onlyLevel);

  if (writeSolutions && Array.isArray(data.levels)) {
    const byId = new Map(report.levels.map((r) => [r.id, r]));
    for (const lvl of data.levels) {
      const r = byId.get(lvl.id);
      if (r && r.solvable) {
        lvl.par = r.minMoves;
        lvl.solution = r.solution;
      }
    }
    fs.writeFileSync(filePath, JSON.stringify(data, null, 2) + "\n", "utf8");
  }

  if (asJson) {
    console.log(JSON.stringify(report, null, 2));
  } else {
    console.log(`\nPRISM VAULT VERIFIER — ${filePath}`);
    console.log("=".repeat(64));
    for (const r of report.levels) {
      const badge = r.passed ? "PASS" : r.solvable ? "WARN" : "FAIL";
      const parStr = r.solvable ? `par=${r.minMoves} (target ${r.targetPar[0]}-${r.targetPar[1]}) bot=${(r.botWinRate * 100).toFixed(0)}%` : "UNSOLVABLE";
      console.log(`[${badge}] L${String(r.id).padStart(2, "0")} (Ch${r.chapter}) ${r.title.padEnd(22)} score=${String(r.score).padStart(3)} | ${parStr}`);
      for (const f of r.failures) console.log(`       ✖ ${f}`);
      for (const w of r.warnings) console.log(`       ! ${w}`);
    }
    console.log("=".repeat(64));
    console.log(
      `Summary: ${report.passedCount}/${report.expectedLevels} passed | ${report.solvableCount}/${report.expectedLevels} solvable | Avg Par: ${report.avgPar} (Ch1=${report.chapterAvgPar[1]}, Ch2=${report.chapterAvgPar[2]}, Ch3=${report.chapterAvgPar[3]}) | Campaign Score: ${report.campaignScore}/100\n`
    );
  }
}
