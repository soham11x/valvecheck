# ValveCheck Failure Gallery

## Case 1: `pid_hard_42__pair_valve_state_flip__edit` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-444 to TK-445?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_42\edit\pid_hard_42__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Counterpart (base):** `pid_hard_42__pair_valve_state_flip__base` -> predicted `{"reachable": false}`

## Case 2: `pid_medium_42__pair_valve_state_flip__edit` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `FLOW_REACHABILITY`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-209 to TK-210?
- **Ground Truth:** `{"reachable": false}`
- **Image:** `outputs\diagrams\pid_all_42\edit\pid_medium_42__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": true}` (raw: `{"reachable": true}`)
- **Counterpart (base):** `pid_medium_42__pair_valve_state_flip__base` -> predicted `{"reachable": true}`

## Case 3: `pid_hard_42__signal_vs_fluid_discrimination` (`SIGNAL_FLUID_CONFUSION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION`
- **Question:** List all component tags directly joined to HX-121 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["HX-122", "V-365"]}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_hard_42.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["FCV-510", "HX-122"]}` (raw: `{
  "pipe_connected_tags": [
    "FCV-510",
    "HX-122"
  ]
}`)

## Case 4: `pid_medium_42__directed_path_audit` (`VISUAL_BLINDNESS_DIRECTION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `MEDIUM` | **Task:** `DIRECTED_PATH_AUDIT`
- **Question:** Is the ordered tag sequence [TK-209 -> V-643 -> J-219 -> V-644] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": true}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_medium_42.png`
- **Predicted JSON:** `{"path_valid": false}` (raw: `{"path_valid": false}`)

## Case 5: `pid_easy_42__valve_fault_impact` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `VALVE_FAULT_IMPACT`
- **Question:** Suppose valve V-592 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [P-554, TK-419, VES-377, VES-378, VES-379] remain reachable via directed process pipes from TK-418?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_easy_42.png`
- **Predicted JSON:** `{"reachable_vessels": ["VES-377", "VES-378", "VES-379"]}` (raw: `{"reachable_vessels": ["VES-377", "VES-378", "VES-379"]}`)

## Case 6: `pid_hard_42__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `ISOLATION_VALVE_ID`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-444 to TK-445. Return an empty list if none qualify or if TK-445 is already unreachable.
- **Ground Truth:** `{"critical_valves": []}`
- **Image:** `outputs\diagrams\pid_all_42\base\pid_hard_42.png`
- **Predicted JSON:** `{"critical_valves": ["V-358"]}` (raw: `{"critical_valves": ["V-358"]}`)

