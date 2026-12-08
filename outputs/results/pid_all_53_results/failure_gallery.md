# ValveCheck Failure Gallery

## Case 1: `pid_easy_53__pair_valve_state_flip__base` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-472 to TK-473?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Counterpart (edit):** `pid_easy_53__pair_valve_state_flip__edit` -> predicted `{"reachable": false}`

## Case 2: `pid_medium_53__pair_valve_state_flip__edit` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-310 to TK-311?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_53\edit\pid_medium_53__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{"reachable": true}`)
- **Counterpart (base):** `pid_medium_53__pair_valve_state_flip__base` -> predicted `{"reachable": true}`

## Case 3: `pid_easy_53__signal_vs_fluid_discrimination` (`SIGNAL_FLUID_CONFUSION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION`
- **Question:** List all component tags directly joined to TK-472 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["V-476"]}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["LT-452", "V-476"]}` (raw: `{
  "pipe_connected_tags": [
    "LT-452",
    "V-476"
  ]
}`)

## Case 4: `pid_hard_53__signal_vs_fluid_discrimination` (`SIGNAL_FLUID_CONFUSION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION`
- **Question:** List all component tags directly joined to HX-438 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["HX-439", "V-377"]}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_hard_53.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["HX-439", "PCV-207"]}` (raw: `{
  "pipe_connected_tags": [
    "HX-439",
    "PCV-207"
  ]
}`)

## Case 5: `pid_easy_53__flow_reachability` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-472 to TK-473?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)

## Case 6: `pid_easy_53__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `ISOLATION_VALVE_ID`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-472 to TK-473. Return an empty list if none qualify or if TK-473 is already unreachable.
- **Ground Truth:** `{"critical_valves": ["V-476", "V-479", "V-480", "V-481", "V-482"]}`
- **Image:** `outputs\diagrams\pid_all_53\base\pid_easy_53.png`
- **Predicted JSON:** `{"critical_valves": ["V-476"]}` (raw: `{
  "critical_valves": [
    "V-476"
  ]
}`)

