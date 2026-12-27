package com.arare.features.impact;

/**
 * Selects which sessions are unlocked for a disruption repair.
 *
 * <p>{@link #IMPACTED} preserves the dependency-scoped repair: only sessions in
 * the reachable impact closure may move and every other session stays
 * {@code @PlanningPin}ned. {@link #FULL} is the escalation path: every session
 * in the schedule is unlocked while the same disruption facts remain enforced,
 * so the operator can test whether a scope-limited failure is recoverable with
 * institution-wide re-optimization.</p>
 */
public enum RepairScope {
    IMPACTED,
    FULL
}
