# ValveCheck Task Gallery

## Task 1: `pid_easy_73__flow_reachability` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `2.14s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-243 to TK-244?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_easy_73.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)

## Task 2: `pid_easy_73__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `ISOLATION_VALVE_ID` | **Score:** `0.00` | **Time Elapsed:** `1.43s`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-243 to TK-244. Return an empty list if none qualify or if TK-244 is already unreachable.
- **Ground Truth:** `{"critical_valves": []}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_easy_73.png`
- **Predicted JSON:** `{"critical_valves": ["V-363"]}` (raw: `{
  "critical_valves": [
    "V-363"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"critical_valves": []}` (score: `1.00`)

## Task 3: `pid_easy_73__valve_fault_impact` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `VALVE_FAULT_IMPACT` | **Score:** `0.00` | **Time Elapsed:** `1.66s`
- **Question:** Suppose valve V-364 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [P-547, P-548, P-549, TK-244, VES-237, VES-238] remain reachable via directed process pipes from TK-243?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_easy_73.png`
- **Predicted JSON:** `{"reachable_vessels": ["P-548", "P-549", "TK-244", "VES-237", "VES-238"]}` (raw: `{"reachable_vessels": ["P-548", "P-549", "TK-244", "VES-237", "VES-238"]}`)
- **Blind Baseline (`text_only`):** `{"reachable_vessels": []}` (score: `1.00`)

## Task 4: `pid_easy_73__signal_vs_fluid_discrimination` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION` | **Score:** `1.00` | **Time Elapsed:** `1.44s`
- **Question:** List all component tags directly joined to TK-243 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["V-363"]}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_easy_73.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["V-363"]}` (raw: `{"pipe_connected_tags": ["V-363"]}`)
- **Blind Baseline (`text_only`):** `{"pipe_connected_tags": []}` (score: `0.00`)

## Task 5: `pid_easy_73__directed_path_audit` (`VISUAL_BLINDNESS_DIRECTION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `DIRECTED_PATH_AUDIT` | **Score:** `0.00` | **Time Elapsed:** `1.24s`
- **Question:** Is the ordered tag sequence [TK-243 -> V-363] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": false}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_easy_73.png`
- **Predicted JSON:** `{"path_valid": true}` (raw: `{
  "path_valid": true
}`)
- **Blind Baseline (`text_only`):** `{"path_valid": false}` (score: `1.00`)

## Task 6: `pid_easy_73__pair_valve_state_flip__base` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.35s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-243 to TK-244?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_easy_73.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)
- **Counterpart (edit):** `pid_easy_73__pair_valve_state_flip__edit` -> predicted `{"reachable": false}`

## Task 7: `pid_easy_73__pair_valve_state_flip__edit` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `1.61s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-243 to TK-244?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_73\edit\pid_easy_73__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)
- **Counterpart (base):** `pid_easy_73__pair_valve_state_flip__base` -> predicted `{"reachable": false}`

## Task 8: `pid_medium_73__flow_reachability` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `1.79s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-348 to TK-350?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_medium_73.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{
  "reachable": true
}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)

## Task 9: `pid_medium_73__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `ISOLATION_VALVE_ID` | **Score:** `0.00` | **Time Elapsed:** `1.35s`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-348 to TK-350. Return an empty list if none qualify or if TK-350 is already unreachable.
- **Ground Truth:** `{"critical_valves": []}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_medium_73.png`
- **Predicted JSON:** `{"critical_valves": ["V-516", "V-517", "V-518", "V-520"]}` (raw: `{
  "critical_valves": [
    "V-516",
    "V-517",
    "V-518",
    "V-520"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"critical_valves": []}` (score: `1.00`)

## Task 10: `pid_medium_73__valve_fault_impact` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `VALVE_FAULT_IMPACT` | **Score:** `0.00` | **Time Elapsed:** `1.45s`
- **Question:** Suppose valve V-516 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [HX-320, P-385, P-386, TK-349, TK-350, VES-193, VES-194, VES-195] remain reachable via directed process pipes from TK-348?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_medium_73.png`
- **Predicted JSON:** `{"reachable_vessels": ["HX-320", "P-385", "P-386", "TK-350", "VES-194", "VES-195"]}` (raw: `{
  "reachable_vessels": [
    "HX-320",
    "P-385",
    "P-386",
    "TK-350",
    "VES-194",
    "VES-195"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"reachable_vessels": []}` (score: `1.00`)

## Task 11: `pid_medium_73__signal_vs_fluid_discrimination` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION` | **Score:** `1.00` | **Time Elapsed:** `1.34s`
- **Question:** List all component tags directly joined to TK-348 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["V-516"]}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_medium_73.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["V-516"]}` (raw: `{"pipe_connected_tags": ["V-516"]}`)
- **Blind Baseline (`text_only`):** `{"pipe_connected_tags": []}` (score: `0.00`)

## Task 12: `pid_medium_73__directed_path_audit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `DIRECTED_PATH_AUDIT` | **Score:** `1.00` | **Time Elapsed:** `1.34s`
- **Question:** Is the ordered tag sequence [TK-348 -> V-516] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": true}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_medium_73.png`
- **Predicted JSON:** `{"path_valid": true}` (raw: `{
  "path_valid": true
}`)
- **Blind Baseline (`text_only`):** `{"path_valid": false}` (score: `0.00`)

## Task 13: `pid_medium_73__pair_valve_state_flip__base` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `1.57s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-348 to TK-350?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_medium_73.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{"reachable": true}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)
- **Counterpart (edit):** `pid_medium_73__pair_valve_state_flip__edit` -> predicted `{"reachable": false}`

## Task 14: `pid_medium_73__pair_valve_state_flip__edit` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `1.63s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-348 to TK-350?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_73\edit\pid_medium_73__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)
- **Counterpart (base):** `pid_medium_73__pair_valve_state_flip__base` -> predicted `{"reachable": true}`

## Task 15: `pid_hard_73__flow_reachability` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `1.65s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-373 to TK-375?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_hard_73.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)

## Task 16: `pid_hard_73__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `ISOLATION_VALVE_ID` | **Score:** `0.75` | **Time Elapsed:** `1.25s`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-373 to TK-375. Return an empty list if none qualify or if TK-375 is already unreachable.
- **Ground Truth:** `{"critical_valves": ["V-449", "V-450", "V-451", "V-459", "V-460"]}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_hard_73.png`
- **Predicted JSON:** `{"critical_valves": ["V-449", "V-450", "V-451"]}` (raw: `{
  "critical_valves": [
    "V-449",
    "V-450",
    "V-451"
  ]
}`)
- **Blind Baseline (`text_only`):** `{"critical_valves": []}` (score: `0.00`)

## Task 17: `pid_hard_73__valve_fault_impact` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `VALVE_FAULT_IMPACT` | **Score:** `0.00` | **Time Elapsed:** `1.25s`
- **Question:** Suppose valve V-449 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [HX-230, HX-231, P-309, P-310, P-311, P-312, TK-374, TK-375, VES-206, VES-207, VES-208, VES-209] remain reachable via directed process pipes from TK-373?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_hard_73.png`
- **Predicted JSON:** `{"reachable_vessels": ["HX-230", "HX-231", "P-310", "P-311", "P-312", "TK-375", "VES-207", "VES-208", "VES-209"]}` (raw: `{"reachable_vessels": ["HX-230", "HX-231", "P-310", "P-311", "P-312", "TK-375", "VES-207", "VES-208", "VES-209"]}`)
- **Blind Baseline (`text_only`):** `{"reachable_vessels": []}` (score: `1.00`)

## Task 18: `pid_hard_73__signal_vs_fluid_discrimination` (`SIGNAL_FLUID_CONFUSION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION` | **Score:** `0.33` | **Time Elapsed:** `1.34s`
- **Question:** List all component tags directly joined to HX-231 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["J-363", "TCV-128"]}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_hard_73.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["CV-608", "TCV-128", "TT-117", "V-458"]}` (raw: `{"pipe_connected_tags": ["CV-608", "TCV-128", "TT-117", "V-458"]}`)
- **Blind Baseline (`text_only`):** `{"pipe_connected_tags": []}` (score: `0.00`)

## Task 19: `pid_hard_73__directed_path_audit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `DIRECTED_PATH_AUDIT` | **Score:** `1.00` | **Time Elapsed:** `1.55s`
- **Question:** Is the ordered tag sequence [P-309 -> V-450 -> V-449 -> TK-373] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": false}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_hard_73.png`
- **Predicted JSON:** `{"path_valid": false}` (raw: `{"path_valid": false}`)
- **Blind Baseline (`text_only`):** `{"path_valid": false}` (score: `1.00`)

## Task 20: `pid_hard_73__pair_valve_state_flip__base` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY` | **Score:** `0.00` | **Time Elapsed:** `1.45s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-373 to TK-375?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_hard_73.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `0.00`)
- **Counterpart (edit):** `pid_hard_73__pair_valve_state_flip__edit` -> predicted `{"reachable": false}`

## Task 21: `pid_hard_73__pair_valve_state_flip__edit` (`PASS`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY` | **Score:** `1.00` | **Time Elapsed:** `1.96s`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-373 to TK-375?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_73\edit\pid_hard_73__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Blind Baseline (`text_only`):** `{"reachable": false}` (score: `1.00`)
- **Counterpart (base):** `pid_hard_73__pair_valve_state_flip__base` -> predicted `{"reachable": false}`

