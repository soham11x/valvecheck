# ValveCheck Task Gallery

## Task 1: `pid_easy_53__flow_reachability` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `4.17s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-472 to TK-473?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)

## Task 2: `pid_easy_53__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `ISOLATION_VALVE_ID` | **Score:** `0.33` | **Time Elapsed:** `1.64s`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-472 to TK-473. Return an empty list if none qualify or if TK-473 is already unreachable.
- **Ground Truth:** `{"critical_valves": ["V-476", "V-479", "V-480", "V-481", "V-482"]}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"critical_valves": ["V-476"]}` (raw: `{
  "critical_valves": [
    "V-476"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"critical_valves": []}` (score: `0.00`)

## Task 3: `pid_easy_53__valve_fault_impact` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `VALVE_FAULT_IMPACT` | **Score:** `1.00` | **Time Elapsed:** `1.65s`
- **Question:** Suppose valve V-476 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [P-329, P-330, P-331, TK-473, VES-315, VES-316] remain reachable via directed process pipes from TK-472?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"reachable_vessels": []}` (raw: `{
  "reachable_vessels": []
}`)
- **Blind Baseline (`text_only`):** `{"reachable_vessels": []}` (score: `1.00`)

## Task 4: `pid_easy_53__signal_vs_fluid_discrimination` (`SIGNAL_FLUID_CONFUSION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION` | **Score:** `0.67` | **Time Elapsed:** `2.06s`
- **Question:** List all component tags directly joined to TK-472 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["V-476"]}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["LT-452", "V-476"]}` (raw: `{
  "pipe_connected_tags": [
    "LT-452",
    "V-476"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"pipe_connected_tags": []}` (score: `0.00`)

## Task 5: `pid_easy_53__directed_path_audit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `DIRECTED_PATH_AUDIT` | **Score:** `1.00` | **Time Elapsed:** `1.25s`
- **Question:** Is the ordered tag sequence [V-479 -> J-304 -> V-476 -> TK-472] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": false}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"path_valid": false}` (raw: `{"path_valid": false}`)
- **Blind Baseline (`text_only`):** `{"path_valid": false}` (score: `1.00`)

## Task 6: `pid_easy_53__pair_valve_state_flip__base` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `1.75s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-472 to TK-473?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)
- **Counterpart (edit):** `pid_easy_53__pair_valve_state_flip__edit` -> predicted `{"reachable": false}`

## Task 7: `pid_easy_53__pair_valve_state_flip__edit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.86s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-472 to TK-473?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_53\edit\pid_easy_53__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)
- **Counterpart (base):** `pid_easy_53__pair_valve_state_flip__base` -> predicted `{"reachable": false}`

## Task 8: `pid_medium_53__flow_reachability` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.86s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-310 to TK-311?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_medium_53.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{"reachable": true}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)

## Task 9: `pid_medium_53__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `ISOLATION_VALVE_ID` | **Score:** `0.50` | **Time Elapsed:** `1.45s`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-310 to TK-311. Return an empty list if none qualify or if TK-311 is already unreachable.
- **Ground Truth:** `{"critical_valves": ["V-310", "V-317", "V-318"]}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_medium_53.png`
- **Predicted JSON:** `{"critical_valves": ["V-310"]}` (raw: `{"critical_valves": ["V-310"]}`)
- **Blind Baseline (`text_only`):** `{"critical_valves": []}` (score: `0.00`)

## Task 10: `pid_medium_53__valve_fault_impact` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `VALVE_FAULT_IMPACT` | **Score:** `1.00` | **Time Elapsed:** `1.54s`
- **Question:** Suppose valve V-310 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [HX-490, P-508, P-509, P-510, TK-311, VES-371, VES-372, VES-373] remain reachable via directed process pipes from TK-310?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_medium_53.png`
- **Predicted JSON:** `{"reachable_vessels": []}` (raw: `{
  "reachable_vessels": []
}`)
- **Blind Baseline (`text_only`):** `{"reachable_vessels": []}` (score: `1.00`)

## Task 11: `pid_medium_53__signal_vs_fluid_discrimination` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION` | **Score:** `1.00` | **Time Elapsed:** `1.45s`
- **Question:** List all component tags directly joined to TK-310 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["V-310"]}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_medium_53.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["V-310"]}` (raw: `{"pipe_connected_tags": ["V-310"]}`)
- **Blind Baseline (`text_only`):** `{"pipe_connected_tags": []}` (score: `0.00`)

## Task 12: `pid_medium_53__directed_path_audit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `DIRECTED_PATH_AUDIT` | **Score:** `1.00` | **Time Elapsed:** `1.24s`
- **Question:** Is the ordered tag sequence [V-311 -> J-368 -> V-310 -> TK-310] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": false}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_medium_53.png`
- **Predicted JSON:** `{"path_valid": false}` (raw: `{"path_valid": false}`)
- **Blind Baseline (`text_only`):** `{"path_valid": false}` (score: `1.00`)

## Task 13: `pid_medium_53__pair_valve_state_flip__base` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.45s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-310 to TK-311?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_medium_53.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{"reachable": true}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)
- **Counterpart (edit):** `pid_medium_53__pair_valve_state_flip__edit` -> predicted `{"reachable": true}`

## Task 14: `pid_medium_53__pair_valve_state_flip__edit` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `1.45s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-310 to TK-311?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_53\edit\pid_medium_53__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{"reachable": true}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)
- **Counterpart (base):** `pid_medium_53__pair_valve_state_flip__base` -> predicted `{"reachable": true}`

## Task 15: `pid_hard_53__flow_reachability` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.65s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-169 to TK-170?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_hard_53.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{
  "reachable": false
}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)

## Task 16: `pid_hard_53__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `ISOLATION_VALVE_ID` | **Score:** `0.00` | **Time Elapsed:** `1.34s`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-169 to TK-170. Return an empty list if none qualify or if TK-170 is already unreachable.
- **Ground Truth:** `{"critical_valves": []}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_hard_53.png`
- **Predicted JSON:** `{"critical_valves": ["V-370"]}` (raw: `{"critical_valves": ["V-370"]}`)
- **Blind Baseline (`text_only`):** `{"critical_valves": []}` (score: `1.00`)

## Task 17: `pid_hard_53__valve_fault_impact` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `VALVE_FAULT_IMPACT` | **Score:** `0.00` | **Time Elapsed:** `1.34s`
- **Question:** Suppose valve V-370 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [HX-437, HX-438, HX-439, P-131, P-132, P-133, TK-170, VES-569, VES-570, VES-571, VES-572, VES-573] remain reachable via directed process pipes from TK-169?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_hard_53.png`
- **Predicted JSON:** `{"reachable_vessels": ["HX-438", "HX-439", "P-133", "TK-170", "VES-572", "VES-573"]}` (raw: `{
  "reachable_vessels": [
    "HX-438",
    "HX-439",
    "P-133",
    "TK-170",
    "VES-572",
    "VES-573"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"reachable_vessels": []}` (score: `1.00`)

## Task 18: `pid_hard_53__signal_vs_fluid_discrimination` (`SIGNAL_FLUID_CONFUSION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION` | **Score:** `0.50` | **Time Elapsed:** `1.65s`
- **Question:** List all component tags directly joined to HX-438 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["HX-439", "V-377"]}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_hard_53.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["HX-439", "PCV-207"]}` (raw: `{
  "pipe_connected_tags": [
    "HX-439",
    "PCV-207"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"pipe_connected_tags": []}` (score: `0.00`)

## Task 19: `pid_hard_53__directed_path_audit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `DIRECTED_PATH_AUDIT` | **Score:** `1.00` | **Time Elapsed:** `1.24s`
- **Question:** Is the ordered tag sequence [TK-169 -> V-370] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": true}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_hard_53.png`
- **Predicted JSON:** `{"path_valid": true}` (raw: `{"path_valid": true}`)
- **Blind Baseline (`text_only`):** `{"path_valid": false}` (score: `0.00`)

## Task 20: `pid_hard_53__pair_valve_state_flip__base` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.55s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-169 to TK-170?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_hard_53.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{
  "reachable": false
}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)
- **Counterpart (edit):** `pid_hard_53__pair_valve_state_flip__edit` -> predicted `{"reachable": true}`

## Task 21: `pid_hard_53__pair_valve_state_flip__edit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `4.21s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-169 to TK-170?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_53\edit\pid_hard_53__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{
  "reachable": true
}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)
- **Counterpart (base):** `pid_hard_53__pair_valve_state_flip__base` -> predicted `{"reachable": false}`

