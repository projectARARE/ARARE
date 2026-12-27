"""Scope-controlled repair experiments on the CB-CTT (ITC-2007/UD2) benchmark.

This is an independent Python harness, not a call into the ARARE backend. It
reuses the same scope semantics: an affected dependency closure (IMPACTED or
one-hop LOCAL) is unlocked while every other lecture is pinned, or every
lecture is unlocked (FULL). Repair is a deterministic-seed min-conflicts tabu
search over lecture placements under the UD2 hard constraints.
"""
from __future__ import annotations

import random
import time
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, Tuple

from cbctt_common import Course, Instance, Lecture, validate_ud2

Position = Tuple[str, int, int]  # room, day, period


@dataclass(frozen=True)
class BaselineLecture:
    idx: int
    course: str
    teacher: str
    curricula: Tuple[str, ...]
    pos: Position


@dataclass(frozen=True)
class Disruption:
    name: str
    kind: str  # teacher | room | slot | special
    day: int
    target: Optional[str | int] = None


@dataclass(frozen=True)
class TrialResult:
    name: str
    scope: str
    budget_seconds: float
    solve_ms: float
    solved: bool
    satisfied: bool
    hard_total: int
    hard_lower_bound: int
    soft_total: int
    changed: int
    scope_size: int
    closure_size: int
    day_size: int
    closure_saturated: bool
    containment_ok: bool
    lectures: Tuple[Lecture, ...]


def curricula_by_course(inst: Instance) -> Dict[str, Tuple[str, ...]]:
    out: Dict[str, List[str]] = {c: [] for c in inst.courses}
    for curriculum, members in inst.curricula.items():
        for course in members:
            out.setdefault(course, []).append(curriculum)
    return {course: tuple(values) for course, values in out.items()}


def baseline_from_solution(inst: Instance, solution: Sequence[Lecture]) -> Tuple[BaselineLecture, ...]:
    cby = curricula_by_course(inst)
    grouped: Dict[str, List[Position]] = defaultdict(list)
    for lec in solution:
        grouped[lec.course].append((lec.room, lec.day, lec.period))
    lectures = []
    for course in inst.course_order:
        for index, pos in enumerate(grouped.get(course, [])):
            info = inst.courses[course]
            lectures.append(
                BaselineLecture(
                    idx=len(lectures),
                    course=course,
                    teacher=info.teacher,
                    curricula=cby.get(course, ()),
                    pos=pos,
                )
            )
    return tuple(lectures)


def build_adjacency(inst: Instance, baseline: Sequence[BaselineLecture]) -> Tuple[Dict[int, Set[int]], Dict[int, int]]:
    by_id = {lec.idx: lec for lec in baseline}
    groups: Dict[Tuple[str, int, str], List[int]] = defaultdict(list)
    for lec in baseline:
        room, day, _ = lec.pos
        groups[("teacher", day, lec.teacher)].append(lec.idx)
        groups[("room", day, room)].append(lec.idx)
        for curriculum in lec.curricula:
            groups[("curriculum", day, curriculum)].append(lec.idx)
    adjacency: Dict[int, Set[int]] = {lec.idx: set() for lec in baseline}
    for ids in groups.values():
        if len(ids) < 2:
            continue
        for i in ids:
            adjacency[i].update(j for j in ids if j != i)
    return adjacency, {lec.idx: by_id[lec.idx].pos[1] for lec in baseline}


def seeds_for(inst: Instance, baseline: Sequence[BaselineLecture], event: Disruption) -> List[int]:
    seeds = []
    for lec in baseline:
        room, day, period = lec.pos
        if event.kind == "teacher":
            hit = day == event.day and lec.teacher == event.target
        elif event.kind == "room":
            hit = day == event.day and room == event.target
        elif event.kind == "slot":
            hit = day == event.day and period == event.target
        elif event.kind == "special":
            hit = day == event.day
        else:
            raise ValueError(event.kind)
        if hit:
            seeds.append(lec.idx)
    return seeds


def expand_scope(
    seeds: Iterable[int],
    adjacency: Dict[int, Set[int]],
    frontier_limit: Optional[int],
) -> Set[int]:
    scope = set(seeds)
    if frontier_limit == 0:
        return scope
    queue = deque(scope)
    depth = {idx: 0 for idx in scope}
    while queue:
        current = queue.popleft()
        if frontier_limit is not None and depth[current] >= frontier_limit:
            continue
        for neighbor in adjacency[current]:
            if neighbor not in scope:
                scope.add(neighbor)
                depth[neighbor] = depth[current] + 1
                queue.append(neighbor)
    return scope


class RepairSearch:
    def __init__(
        self,
        inst: Instance,
        baseline: Sequence[BaselineLecture],
        event: Disruption,
        scope_ids: Set[int],
        seed: int,
    ):
        self.inst = inst
        self.baseline = baseline
        self.event = event
        self.scope_ids = scope_ids
        self.rng = random.Random(seed)
        self.lectures = baseline
        self.pos: Dict[int, Optional[Position]] = {lec.idx: lec.pos for lec in baseline}
        self.movable = set(scope_ids)
        self.room_occ: Counter = Counter()
        self.teacher_occ: Counter = Counter()
        self.curriculum_occ: Counter = Counter()
        for lec in baseline:
            self._add_occ(lec, lec.pos)

        self.seeds = set(seeds_for(inst, baseline, event))
        for idx in self.seeds:
            self._remove_lecture(idx)

        self.blocked_room_days = set()
        self.blocked_teacher_days = set()
        self.blocked_slots = set()
        self.blocked_days = set()
        if event.kind == "teacher":
            self.blocked_teacher_days.add((str(event.target), event.day))
        elif event.kind == "room":
            self.blocked_room_days.add((str(event.target), event.day))
        elif event.kind == "slot":
            self.blocked_slots.add((event.day, int(event.target)))
        elif event.kind == "special":
            self.blocked_days.add(event.day)

        self.candidates: Dict[str, List[Position]] = {}
        for course_id, course in inst.courses.items():
            positions = []
            for day in range(inst.days):
                for period in range(inst.periods_per_day):
                    if (course_id, day, period) in inst.unavailable:
                        continue
                    for room in inst.rooms:
                        positions.append((room, day, period))
            self.candidates[course_id] = positions

    def _allowed(self, lec: BaselineLecture, pos: Position) -> bool:
        room, day, period = pos
        if (lec.course, day, period) in self.inst.unavailable:
            return False
        if (lec.teacher, day) in self.blocked_teacher_days:
            return False
        if (room, day) in self.blocked_room_days:
            return False
        if (day, period) in self.blocked_slots:
            return False
        if day in self.blocked_days:
            return False
        return True

    def _add_occ(self, lec: BaselineLecture, pos: Position) -> None:
        room, day, period = pos
        self.room_occ[(room, day, period)] += 1
        self.teacher_occ[(lec.teacher, day, period)] += 1
        for curriculum in lec.curricula:
            self.curriculum_occ[(curriculum, day, period)] += 1

    def _remove_occ(self, lec: BaselineLecture, pos: Position) -> None:
        room, day, period = pos
        self.room_occ[(room, day, period)] -= 1
        self.teacher_occ[(lec.teacher, day, period)] -= 1
        for curriculum in lec.curricula:
            self.curriculum_occ[(curriculum, day, period)] -= 1

    def _place(self, lec: BaselineLecture, pos: Position) -> None:
        self.pos[lec.idx] = pos
        self._add_occ(lec, pos)

    def _unplace(self, lec: BaselineLecture) -> None:
        old = self.pos[lec.idx]
        if old is not None:
            self._remove_occ(lec, old)
            self.pos[lec.idx] = None

    def _remove_lecture(self, idx: int) -> None:
        self._unplace(self.lectures[idx])

    def _conflicts_at(self, lec: BaselineLecture, pos: Position) -> int:
        room, day, period = pos
        conflicts = self.room_occ[(room, day, period)]
        conflicts += self.teacher_occ[(lec.teacher, day, period)]
        for curriculum in lec.curricula:
            conflicts += self.curriculum_occ[(curriculum, day, period)]
        return conflicts

    def _conflicts_current(self, lec: BaselineLecture) -> int:
        pos = self.pos[lec.idx]
        if pos is None:
            return 1000
        room, day, period = pos
        conflicts = self.room_occ[(room, day, period)] - 1
        conflicts += self.teacher_occ[(lec.teacher, day, period)] - 1
        for curriculum in lec.curricula:
            conflicts += self.curriculum_occ[(curriculum, day, period)] - 1
        return conflicts + (1 if not self._allowed(lec, pos) else 0)

    def _penalty(self) -> int:
        unplaced = sum(1 for idx in self.movable if self.pos[idx] is None)
        placed_conflicts = 0
        for idx in self.movable:
            if self.pos[idx] is not None:
                placed_conflicts += self._conflicts_current(self.lectures[idx])
        return 1000 * unplaced + placed_conflicts

    def _snapshot(self) -> Dict[int, Optional[Position]]:
        return dict(self.pos)

    def _restore(self, snapshot: Dict[int, Optional[Position]]) -> None:
        self.pos = dict(snapshot)
        self.room_occ.clear()
        self.teacher_occ.clear()
        self.curriculum_occ.clear()
        for lec in self.lectures:
            pos = self.pos[lec.idx]
            if pos is not None:
                self._add_occ(lec, pos)

    def _choose_position(
        self,
        lec: BaselineLecture,
        tabu_until: Dict[Tuple[int, Position], int],
        iteration: int,
        random_walk: bool,
    ) -> Optional[Position]:
        options = [p for p in self.candidates[lec.course] if self._allowed(lec, p)]
        if not options:
            return None
        scored = []
        for pos in options:
            tabu = tabu_until.get((lec.idx, pos), -1) > iteration
            if tabu:
                continue
            cost = self._conflicts_at(lec, pos)
            scored.append((cost, pos))
        if not scored:
            scored = [(self._conflicts_at(lec, pos), pos) for pos in options]
        best_cost = min(cost for cost, _ in scored)
        best = [pos for cost, pos in scored if cost == best_cost]
        if random_walk and self.rng.random() < 0.25:
            near = sorted(scored, key=lambda item: item[0])[: min(8, len(scored))]
            return self.rng.choice(near)[1]
        return self.rng.choice(best)

    def solve(self, budget_seconds: float) -> Tuple[Dict[int, Optional[Position]], bool, float]:
        started = time.perf_counter()
        deadline = started + budget_seconds
        tabu_until: Dict[Tuple[int, Position], int] = {}
        iteration = 0
        best_penalty = self._penalty()
        best_snapshot = self._snapshot()
        bad_cache: List[int] = []
        self.last_iterations = 0
        last_improvement = 0

        while True:
            if iteration % 64 == 0 and time.perf_counter() >= deadline:
                break
            movable_unplaced = [idx for idx in self.movable if self.pos[idx] is None]
            if movable_unplaced:
                target_idx = self.rng.choice(movable_unplaced)
                lec = self.lectures[target_idx]
                old_pos = None
            else:
                if iteration % 20 == 0:
                    bad_cache = []
                else:
                    bad_cache = [
                        idx for idx in bad_cache
                        if self.pos[idx] is not None and self._conflicts_current(self.lectures[idx]) > 0
                    ]
                if not bad_cache:
                    # The cached lectures may have been resolved by the previous move.
                    for idx in self.movable:
                        pos = self.pos[idx]
                        if pos is not None and self._conflicts_current(self.lectures[idx]) > 0:
                            bad_cache.append(idx)
                if not bad_cache:
                    elapsed_ms = (time.perf_counter() - started) * 1000.0
                    if self._penalty() == 0:
                        self.last_iterations = iteration
                        return self._snapshot(), True, elapsed_ms
                    bad_cache = list(self.movable)
                target_idx = self.rng.choice(bad_cache)
                lec = self.lectures[target_idx]
                old_pos = self.pos[target_idx]
                self._unplace(lec)
                if old_pos is not None:
                    tabu_until[(target_idx, old_pos)] = iteration + self.rng.randint(5, 12)

            new_pos = self._choose_position(lec, tabu_until, iteration, random_walk=True)
            if new_pos is None:
                if old_pos is not None and self.pos[target_idx] is None:
                    self._place(lec, old_pos)
                iteration += 1
                if time.perf_counter() >= deadline:
                    break
                continue
            self._place(lec, new_pos)

            if iteration % 50 == 0:
                penalty = self._penalty()
                if penalty < best_penalty:
                    best_penalty = penalty
                    best_snapshot = self._snapshot()
                    last_improvement = iteration
                if penalty == 0:
                    elapsed_ms = (time.perf_counter() - started) * 1000.0
                    self.last_iterations = iteration
                    return self._snapshot(), True, elapsed_ms
                if iteration - last_improvement >= 400:
                    for _ in range(4):
                        placed = [idx for idx in self.movable if self.pos[idx] is not None]
                        if not placed:
                            break
                        kick_idx = self.rng.choice(placed)
                        kick_lec = self.lectures[kick_idx]
                        options = [p for p in self.candidates[kick_lec.course] if self._allowed(kick_lec, p)]
                        if not options:
                            continue
                        self._unplace(kick_lec)
                        scored = sorted((self._conflicts_at(kick_lec, p), p) for p in options)
                        top = scored[: min(12, len(scored))]
                        self._place(kick_lec, self.rng.choice(top)[1])
                    bad_cache = []
                    tabu_until.clear()
                    last_improvement = iteration
            iteration += 1

        # Keep the best state seen; verify feasibility explicitly.
        self._restore(best_snapshot)
        self.last_iterations = iteration
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return best_snapshot, self._penalty() == 0, elapsed_ms


def _matching_deficiency(copies: Sequence[Sequence[Tuple[int, int]]]) -> int:
    match: Dict[Tuple[int, int], int] = {}

    def augment(copy_idx: int, seen: Set[Tuple[int, int]]) -> bool:
        for period in copies[copy_idx]:
            if period in seen:
                continue
            seen.add(period)
            owner = match.get(period)
            if owner is None or augment(owner, seen):
                match[period] = copy_idx
                return True
        return False

    matched = 0
    for copy_idx in range(len(copies)):
        if augment(copy_idx, set()):
            matched += 1
    return len(copies) - matched


def feasibility_lower_bound(
    inst: Instance,
    baseline: Sequence[BaselineLecture],
    event: Disruption,
) -> int:
    blocked_periods: Set[Tuple[int, int]] = set()
    if event.kind == "special":
        for period in range(inst.periods_per_day):
            blocked_periods.add((event.day, period))
    elif event.kind == "slot":
        blocked_periods.add((event.day, int(event.target)))

    def blocked_by_teacher(teacher: str, day: int) -> bool:
        return event.kind == "teacher" and teacher == event.target and day == event.day

    def lecture_periods(course_id: str, teacher: str) -> List[Tuple[int, int]]:
        periods = []
        for day in range(inst.days):
            if blocked_by_teacher(teacher, day):
                continue
            for period in range(inst.periods_per_day):
                if (day, period) in blocked_periods:
                    continue
                if (course_id, day, period) in inst.unavailable:
                    continue
                periods.append((day, period))
        return periods

    available_room_slots = 0
    for day in range(inst.days):
        for period in range(inst.periods_per_day):
            if (day, period) in blocked_periods:
                continue
            for room in inst.rooms:
                if event.kind == "room" and room == event.target and day == event.day:
                    continue
                available_room_slots += 1
    room_lb = max(0, len(baseline) - available_room_slots)

    course_lb = 0
    for course_id, course in inst.courses.items():
        usable = len(lecture_periods(course_id, course.teacher))
        course_lb += max(0, course.lectures - usable)

    curriculum_lb = 0
    for members in inst.curricula.values():
        copies: List[List[Tuple[int, int]]] = []
        for course_id in members:
            course = inst.courses[course_id]
            periods = lecture_periods(course_id, course.teacher)
            copies.extend([periods] * course.lectures)
        curriculum_lb += _matching_deficiency(copies)

    by_teacher: Dict[str, List[str]] = defaultdict(list)
    for course_id, course in inst.courses.items():
        by_teacher[course.teacher].append(course_id)
    teacher_lb = 0
    for teacher, course_ids in by_teacher.items():
        copies = []
        for course_id in course_ids:
            course = inst.courses[course_id]
            periods = lecture_periods(course_id, teacher)
            copies.extend([periods] * course.lectures)
        teacher_lb += _matching_deficiency(copies)

    return room_lb + course_lb + curriculum_lb + teacher_lb


def run_trial(
    inst: Instance,
    baseline: Sequence[BaselineLecture],
    adjacency: Dict[int, Set[int]],
    event: Disruption,
    scope: str,
    budget_seconds: float,
    seed: int,
) -> TrialResult:
    seeds = seeds_for(inst, baseline, event)
    if scope == "LOCAL":
        scope_ids = expand_scope(seeds, adjacency, frontier_limit=1)
    elif scope == "IMPACTED":
        scope_ids = expand_scope(seeds, adjacency, frontier_limit=None)
    elif scope == "FULL":
        scope_ids = {lec.idx for lec in baseline}
    else:
        raise ValueError(scope)

    search = RepairSearch(inst, baseline, event, scope_ids, seed)
    snapshot, feasible, solve_ms = search.solve(budget_seconds)
    lectures_out = []
    for lec in baseline:
        pos = snapshot[lec.idx]
        if pos is None:
            continue
        room, day, period = pos
        lectures_out.append(Lecture(lec.course, room, day, period))
    report = validate_ud2(inst, lectures_out)
    lower_bound = feasibility_lower_bound(inst, baseline, event)
    changed = sum(1 for lec in baseline if snapshot[lec.idx] != lec.pos)
    day_lectures = [lec for lec in baseline if lec.pos[1] == event.day]
    closure = expand_scope(seeds, adjacency, frontier_limit=None) if scope != "FULL" else scope_ids
    if scope == "FULL":
        closure_ids = expand_scope(seeds, adjacency, frontier_limit=None)
    else:
        closure_ids = closure
    closure_saturated = len(closure_ids) == len(day_lectures)
    containment_ok = all(
        snapshot[lec.idx] == lec.pos
        for lec in baseline
        if lec.idx not in closure_ids
    )
    satisfied = seeds_satisfied(inst, baseline, event, snapshot)
    return TrialResult(
        name=event.name,
        scope=scope,
        budget_seconds=budget_seconds,
        solve_ms=solve_ms,
        solved=report["hard_total"] == 0,
        satisfied=satisfied,
        hard_total=report["hard_total"],
        hard_lower_bound=lower_bound,
        soft_total=report["soft_total"],
        changed=changed,
        scope_size=len(scope_ids),
        closure_size=len(closure_ids),
        day_size=len(day_lectures),
        closure_saturated=closure_saturated,
        containment_ok=containment_ok,
        lectures=tuple(lectures_out),
    )


def seeds_satisfied(
    inst: Instance,
    baseline: Sequence[BaselineLecture],
    event: Disruption,
    snapshot: Dict[int, Optional[Position]],
) -> bool:
    for idx in seeds_for(inst, baseline, event):
        pos = snapshot[idx]
        if pos is None:
            return False
        room, day, period = pos
        if event.kind == "teacher" and day == event.day:
            return False
        if event.kind == "room" and room == event.target and day == event.day:
            return False
        if event.kind == "slot" and day == event.day and period == event.target:
            return False
        if event.kind == "special" and day == event.day:
            return False
    return True


def build_scenarios(inst: Instance, baseline: Sequence[BaselineLecture]) -> List[Disruption]:
    by_day = defaultdict(list)
    for lec in baseline:
        by_day[lec.pos[1]].append(lec)
    ranked_days = sorted(by_day, key=lambda d: (-len(by_day[d]), d))
    scenarios: List[Disruption] = []
    for day in ranked_days[:2]:
        day_lectures = by_day[day]
        teacher_counts = Counter(lec.teacher for lec in day_lectures)
        room_counts = Counter(lec.pos[0] for lec in day_lectures)
        slot_counts = Counter(lec.pos[2] for lec in day_lectures)
        for rank, (teacher, _) in enumerate(sorted(teacher_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:2], 1):
            scenarios.append(Disruption(f"teacher_d{day}_r{rank}_{teacher}", "teacher", day, teacher))
        for rank, (room, _) in enumerate(sorted(room_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:2], 1):
            scenarios.append(Disruption(f"room_d{day}_r{rank}_{room}", "room", day, room))
        for rank, (period, _) in enumerate(sorted(slot_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:2], 1):
            scenarios.append(Disruption(f"slot_d{day}_r{rank}_{period}", "slot", day, period))
        scenarios.append(Disruption(f"special_d{day}", "special", day))
    return scenarios
