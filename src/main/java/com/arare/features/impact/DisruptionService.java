package com.arare.features.impact;

import com.arare.features.solvejob.SolveJobResponse;

public interface DisruptionService {

    /**
     * Preview which sessions would be impacted by a disruption.
     * Does NOT re-solve — purely analytical.
     * @param scheduleId The active schedule to analyze.
     * @param request    Disruption description.
     * @return List of affected sessions and their IDs.
     */
    DisruptionResponse previewImpact(Long scheduleId, DisruptionRequest request);

    /**
     * Apply a disruption: automatically finds impacted sessions and triggers
     * partial re-optimization on only those sessions.
     * @param scheduleId The schedule to update.
     * @param request    Disruption description.
     * @return The solve job (async) that will re-optimize the impacted sessions.
     */
    SolveJobResponse applyDisruption(Long scheduleId, DisruptionRequest request);

    /**
     * Apply a disruption with an explicit repair scope and optional solver
     * budget. {@link RepairScope#IMPACTED} is the default minimal repair;
     * {@link RepairScope#FULL} unlocks every session as an escalation path.
     *
     * @param scheduleId         The schedule to update.
     * @param request            Disruption description.
     * @param repairScope        Which sessions may move (null means IMPACTED).
     * @param solvingTimeSeconds Optional override of the solve budget.
     * @return The solve job (async) that repairs the schedule.
     */
    SolveJobResponse applyDisruption(
        Long scheduleId,
        DisruptionRequest request,
        RepairScope repairScope,
        Integer solvingTimeSeconds
    );
}
