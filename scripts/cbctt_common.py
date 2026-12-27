"""Parser and independent UD2 validator for the CB-CTT (.ectt) benchmark.

Implements the ITC-2007 Track 3/UD2 hard constraints and weighted soft
objective, used to verify downloaded OptHub solutions before experiments.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple


@dataclass(frozen=True)
class Course:
    id: str
    teacher: str
    lectures: int
    min_days: int
    students: int


@dataclass(frozen=True)
class Room:
    id: str
    capacity: int


@dataclass(frozen=True)
class Instance:
    name: str
    days: int
    periods_per_day: int
    courses: Dict[str, Course]
    rooms: Dict[str, Room]
    curricula: Dict[str, Tuple[str, ...]]
    unavailable: frozenset[Tuple[str, int, int]]
    course_order: Tuple[str, ...]


@dataclass(frozen=True)
class Lecture:
    course: str
    room: str
    day: int
    period: int


def parse_ectt(path: str | Path) -> Instance:
    lines = [line.strip() for line in Path(path).read_text(encoding="utf-8-sig").splitlines()]
    header = {}
    sections: Dict[str, List[str]] = {}
    current = None
    for line in lines:
        if not line:
            continue
        if line == "END.":
            break
        if line.endswith(":") and line[:-1].isupper():
            current = line[:-1]
            sections[current] = []
            continue
        if current is None:
            key, _, value = line.partition(":")
            header[key.strip()] = value.strip()
        else:
            sections.setdefault(current, []).append(line)

    courses: Dict[str, Course] = {}
    order: List[str] = []
    for line in sections.get("COURSES", []):
        parts = line.split()
        c = Course(parts[0], parts[1], int(parts[2]), int(parts[3]), int(parts[4]))
        courses[c.id] = c
        order.append(c.id)

    rooms = {}
    for line in sections.get("ROOMS", []):
        parts = line.split()
        rooms[parts[0]] = Room(parts[0], int(parts[1]))

    curricula = {}
    for line in sections.get("CURRICULA", []):
        parts = line.split()
        curricula[parts[0]] = tuple(parts[2:2 + int(parts[1])])

    unavailable = set()
    for line in sections.get("UNAVAILABILITY_CONSTRAINTS", []):
        parts = line.split()
        unavailable.add((parts[0], int(parts[1]), int(parts[2])))

    return Instance(
        name=header.get("Name", Path(path).stem),
        days=int(header["Days"]),
        periods_per_day=int(header["Periods_per_day"]),
        courses=courses,
        rooms=rooms,
        curricula=curricula,
        unavailable=frozenset(unavailable),
        course_order=tuple(order),
    )


def parse_solution(path: str | Path) -> List[Lecture]:
    lectures = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        parts = line.split()
        if len(parts) != 4:
            continue
        if not (parts[2].isdigit() and parts[3].isdigit()):
            continue
        lectures.append(Lecture(parts[0], parts[1], int(parts[2]), int(parts[3])))
    return lectures


def _curricula_by_course(inst: Instance) -> Dict[str, Tuple[str, ...]]:
    out: Dict[str, List[str]] = {c: [] for c in inst.courses}
    for curriculum, members in inst.curricula.items():
        for course in members:
            out.setdefault(course, []).append(curriculum)
    return {course: tuple(values) for course, values in out.items()}


def validate_ud2(inst: Instance, lectures: Sequence[Lecture]) -> dict:
    hard: Dict[str, int] = {
        "lecture_count": 0,
        "course_distinct_period": 0,
        "room_occupancy": 0,
        "teacher_conflict": 0,
        "curriculum_conflict": 0,
        "availability": 0,
        "unknown_reference": 0,
        "out_of_range": 0,
    }
    counts: Dict[str, int] = {}
    room_slot: Dict[Tuple[str, int, int], int] = {}
    teacher_slot: Dict[Tuple[str, int, int], int] = {}
    curriculum_slot: Dict[Tuple[str, int, int], int] = {}
    course_period: Dict[Tuple[str, int, int], int] = {}
    cby = _curricula_by_course(inst)

    for lec in lectures:
        if lec.course not in inst.courses or lec.room not in inst.rooms:
            hard["unknown_reference"] += 1
            continue
        if not (0 <= lec.day < inst.days and 0 <= lec.period < inst.periods_per_day):
            hard["out_of_range"] += 1
            continue
        course = inst.courses[lec.course]
        counts[lec.course] = counts.get(lec.course, 0) + 1
        room_slot[(lec.room, lec.day, lec.period)] = room_slot.get((lec.room, lec.day, lec.period), 0) + 1
        teacher_slot[(course.teacher, lec.day, lec.period)] = teacher_slot.get((course.teacher, lec.day, lec.period), 0) + 1
        for curriculum in cby[lec.course]:
            curriculum_slot[(curriculum, lec.day, lec.period)] = curriculum_slot.get((curriculum, lec.day, lec.period), 0) + 1
        course_period[(lec.course, lec.day, lec.period)] = course_period.get((lec.course, lec.day, lec.period), 0) + 1
        if (lec.course, lec.day, lec.period) in inst.unavailable:
            hard["availability"] += 1

    hard["lecture_count"] = sum(abs(counts.get(c.id, 0) - c.lectures) for c in inst.courses.values())
    hard["course_distinct_period"] = sum(max(0, n - 1) for n in course_period.values())
    hard["room_occupancy"] = sum(max(0, n - 1) for n in room_slot.values())
    hard["teacher_conflict"] = sum(max(0, n - 1) for n in teacher_slot.values())
    hard["curriculum_conflict"] = sum(max(0, n - 1) for n in curriculum_slot.values())

    room_capacity = 0
    min_days = 0
    room_stability = 0
    days_by_course: Dict[str, set] = {}
    rooms_by_course: Dict[str, set] = {}
    for lec in lectures:
        if lec.course not in inst.courses or lec.room not in inst.rooms:
            continue
        course = inst.courses[lec.course]
        room = inst.rooms[lec.room]
        room_capacity += max(0, course.students - room.capacity)
        days_by_course.setdefault(lec.course, set()).add(lec.day)
        rooms_by_course.setdefault(lec.course, set()).add(lec.room)
    for course in inst.courses.values():
        min_days += max(0, course.min_days - len(days_by_course.get(course.id, set()))) * 5
        if rooms_by_course.get(course.id):
            room_stability += len(rooms_by_course[course.id]) - 1

    isolated = 0
    slots_by_curriculum_day: Dict[Tuple[str, int], set] = {}
    for lec in lectures:
        for curriculum in cby.get(lec.course, ()):
            slots_by_curriculum_day.setdefault((curriculum, lec.day), set()).add(lec.period)
    for (curriculum, day), periods in slots_by_curriculum_day.items():
        for period in periods:
            if period - 1 not in periods and period + 1 not in periods:
                isolated += 1

    soft = {
        "room_capacity": room_capacity,
        "min_working_days": min_days,
        "curriculum_compactness": 2 * isolated,
        "room_stability": room_stability,
    }
    hard_total = sum(hard.values())
    return {
        "name": inst.name,
        "lectures": len(lectures),
        "hard": hard,
        "hard_total": hard_total,
        "soft": soft,
        "soft_total": sum(soft.values()),
    }
