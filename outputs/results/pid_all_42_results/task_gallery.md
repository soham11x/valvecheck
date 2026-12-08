# ValveCheck Task Gallery

## Task 1: `pid_easy_42__flow_reachability` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.90s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-418 to TK-419?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_easy_42.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)

## Task 2: `pid_easy_42__isolation_valve_id` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `ISOLATION_VALVE_ID` | **Score:** `1.00` | **Time Elapsed:** `1.41s`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-418 to TK-419. Return an empty list if none qualify or if TK-419 is already unreachable.
- **Ground Truth:** `{"critical_valves": []}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_easy_42.png`
- **Predicted JSON:** `{"critical_valves": []}` (raw: `{
  "critical_valves": []
}`)
- **Blind Baseline (`text_only`):** `{"critical_valves": []}` (score: `1.00`)

## Task 3: `pid_easy_42__valve_fault_impact` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `VALVE_FAULT_IMPACT` | **Score:** `0.00` | **Time Elapsed:** `1.84s`
- **Question:** Suppose valve V-592 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [P-554, TK-419, VES-377, VES-378, VES-379] remain reachable via directed process pipes from TK-418?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_easy_42.png`
- **Predicted JSON:** `{"reachable_vessels": ["VES-377", "VES-378", "VES-379"]}` (raw: `{"reachable_vessels": ["VES-377", "VES-378", "VES-379"]}`)
- **Blind Baseline (`text_only`):** `{"reachable_vessels": []}` (score: `1.00`)

## Task 4: `pid_easy_42__signal_vs_fluid_discrimination` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION` | **Score:** `1.00` | **Time Elapsed:** `1.80s`
- **Question:** List all component tags directly joined to TK-418 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["V-591"]}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_easy_42.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["V-591"]}` (raw: `{
  "pipe_connected_tags": [
    "V-591"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"pipe_connected_tags": []}` (score: `0.00`)

## Task 5: `pid_easy_42__directed_path_audit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `DIRECTED_PATH_AUDIT` | **Score:** `1.00` | **Time Elapsed:** `1.79s`
- **Question:** Is the ordered tag sequence [TK-418 -> V-591] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": false}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_easy_42.png`
- **Predicted JSON:** `{"path_valid": false}` (raw: `{"path_valid": false}`)
- **Blind Baseline (`text_only`):** `{"path_valid": false}` (score: `1.00`)

## Task 6: `pid_easy_42__pair_valve_state_flip__base` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.61s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-418 to TK-419?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_easy_42.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)
- **Counterpart (edit):** `pid_easy_42__pair_valve_state_flip__edit` -> predicted `{"reachable": true}`

## Task 7: `pid_easy_42__pair_valve_state_flip__edit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `2.12s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-418 to TK-419?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_42\edit\pid_easy_42__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{"reachable": true}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)
- **Counterpart (base):** `pid_easy_42__pair_valve_state_flip__base` -> predicted `{"reachable": false}`

## Task 8: `pid_medium_42__flow_reachability` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `2.59s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-209 to TK-210?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_medium_42.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)

## Task 9: `pid_medium_42__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `ISOLATION_VALVE_ID` | **Score:** `0.50` | **Time Elapsed:** `1.44s`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-209 to TK-210. Return an empty list if none qualify or if TK-210 is already unreachable.
- **Ground Truth:** `{"critical_valves": ["V-643", "V-650", "V-651"]}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_medium_42.png`
- **Predicted JSON:** `{"critical_valves": ["V-643"]}` (raw: `{
  "critical_valves": [
    "V-643"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"critical_valves": []}` (score: `0.00`)

## Task 10: `pid_medium_42__valve_fault_impact` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `VALVE_FAULT_IMPACT` | **Score:** `1.00` | **Time Elapsed:** `3.07s`
- **Question:** Suppose valve V-643 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [HX-389, P-204, P-205, P-206, TK-210, VES-519, VES-520, VES-521] remain reachable via directed process pipes from TK-209?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_medium_42.png`
- **Predicted JSON:** `{"reachable_vessels": []}` (raw: `{
  "reachable_vessels": []
}`)
- **Blind Baseline (`text_only`):** `{"reachable_vessels": []}` (score: `1.00`)

## Task 11: `pid_medium_42__signal_vs_fluid_discrimination` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION` | **Score:** `1.00` | **Time Elapsed:** `1.68s`
- **Question:** List all component tags directly joined to TK-209 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["V-643"]}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_medium_42.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["V-643"]}` (raw: `{"pipe_connected_tags": ["V-643"]}`)
- **Blind Baseline (`text_only`):** `{"pipe_connected_tags": []}` (score: `0.00`)

## Task 12: `pid_medium_42__directed_path_audit` (`VISUAL_BLINDNESS_DIRECTION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `DIRECTED_PATH_AUDIT` | **Score:** `0.00` | **Time Elapsed:** `1.54s`
- **Question:** Is the ordered tag sequence [TK-209 -> V-643 -> J-219 -> V-644] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": true}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_medium_42.png`
- **Predicted JSON:** `{"path_valid": false}` (raw: `{"path_valid": false}`)
- **Blind Baseline (`text_only`):** `{"path_valid": false}` (score: `0.00`)

## Task 13: `pid_medium_42__pair_valve_state_flip__base` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `2.54s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-209 to TK-210?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_medium_42.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{"reachable": true}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)
- **Counterpart (edit):** `pid_medium_42__pair_valve_state_flip__edit` -> predicted `{"reachable": true}`

## Task 14: `pid_medium_42__pair_valve_state_flip__edit` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `2.04s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-209 to TK-210?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_42\edit\pid_medium_42__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{"reachable": true}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)
- **Counterpart (base):** `pid_medium_42__pair_valve_state_flip__base` -> predicted `{"reachable": true}`

## Task 15: `pid_hard_42__flow_reachability` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `2.12s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-444 to TK-445?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_hard_42.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{
  "reachable": false
}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)

## Task 16: `pid_hard_42__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `ISOLATION_VALVE_ID` | **Score:** `0.00` | **Time Elapsed:** `1.34s`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-444 to TK-445. Return an empty list if none qualify or if TK-445 is already unreachable.
- **Ground Truth:** `{"critical_valves": []}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_hard_42.png`
- **Predicted JSON:** `{"critical_valves": ["V-358"]}` (raw: `{"critical_valves": ["V-358"]}`)
- **Blind Baseline (`text_only`):** `{"critical_valves": []}` (score: `1.00`)

## Task 17: `pid_hard_42__valve_fault_impact` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `VALVE_FAULT_IMPACT` | **Score:** `0.00` | **Time Elapsed:** `1.39s`
- **Question:** Suppose valve V-358 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [HX-120, HX-121, HX-122, P-262, P-263, P-264, TK-445, VES-645, VES-646, VES-647, VES-648, VES-649] remain reachable via directed process pipes from TK-444?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_hard_42.png`
- **Predicted JSON:** `{"reachable_vessels": ["HX-121", "HX-122", "P-264", "TK-445", "VES-648", "VES-649"]}` (raw: `{"reachable_vessels": ["HX-121", "HX-122", "P-264", "TK-445", "VES-648", "VES-649"]}`)
- **Blind Baseline (`text_only`):** `{"reachable_vessels": []}` (score: `1.00`)

## Task 18: `pid_hard_42__signal_vs_fluid_discrimination` (`SIGNAL_FLUID_CONFUSION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION` | **Score:** `0.50` | **Time Elapsed:** `1.52s`
- **Question:** List all component tags directly joined to HX-121 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["HX-122", "V-365"]}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_hard_42.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["FCV-510", "HX-122"]}` (raw: `{
  "pipe_connected_tags": [
    "FCV-510",
    "HX-122"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"pipe_connected_tags": []}` (score: `0.00`)

## Task 19: `pid_hard_42__directed_path_audit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `DIRECTED_PATH_AUDIT` | **Score:** `1.00` | **Time Elapsed:** `1.47s`
- **Question:** Is the ordered tag sequence [TK-444 -> V-358] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": true}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_hard_42.png`
- **Predicted JSON:** `{"path_valid": true}` (raw: `{
  "path_valid": true
}`)
- **Blind Baseline (`text_only`):** `{"path_valid": false}` (score: `0.00`)

## Task 20: `pid_hard_42__pair_valve_state_flip__base` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.67s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-444 to TK-445?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_hard_42.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{
  "reachable": false
}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)
- **Counterpart (edit):** `pid_hard_42__pair_valve_state_flip__edit` -> predicted `{"reachable": false}`

## Task 21: `pid_hard_42__pair_valve_state_flip__edit` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `2.69s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-444 to TK-445?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_42\edit\pid_hard_42__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)
- **Counterpart (base):** `pid_hard_42__pair_valve_state_flip__base` -> predicted `{"reachable": false}`

