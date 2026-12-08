# ValveCheck Failure Gallery

## Case 1: `pid_easy_73__pair_valve_state_flip__edit` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `FLOW_REACHABILITY`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-243 to TK-244?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_73\edit\pid_easy_73__cf_valve_state_flip.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Counterpart (base):** `pid_easy_73__pair_valve_state_flip__base` -> predicted `{"reachable": false}`

## Case 2: `pid_hard_73__pair_valve_state_flip__base` (`VISUAL_BLINDNESS_VALVE`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `FLOW_REACHABILITY`
- **Question:** Following only solid directed process pipes and respecting displayed valve states (solid filled valves are closed and block flow; dashed signal lines carry no fluid), can fluid flow from TK-373 to TK-375?
- **Ground Truth:** `{"reachable": true}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_hard_73.png`
- **Predicted JSON:** `{"reachable": false}` (raw: `{"reachable": false}`)
- **Counterpart (edit):** `pid_hard_73__pair_valve_state_flip__edit` -> predicted `{"reachable": false}`

## Case 3: `pid_hard_73__signal_vs_fluid_discrimination` (`SIGNAL_FLUID_CONFUSION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `HARD` | **Task:** `SIGNAL_VS_FLUID_DISCRIMINATION`
- **Question:** List all component tags directly joined to HX-231 by a single solid process pipe edge (considering either pipe direction and ignoring valve state). Exclude any components connected only by dashed signal lines.
- **Ground Truth:** `{"pipe_connected_tags": ["J-363", "TCV-128"]}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_hard_73.png`
- **Predicted JSON:** `{"pipe_connected_tags": ["CV-608", "TCV-128", "TT-117", "V-458"]}` (raw: `{"pipe_connected_tags": ["CV-608", "TCV-128", "TT-117", "V-458"]}`)

## Case 4: `pid_easy_73__directed_path_audit` (`VISUAL_BLINDNESS_DIRECTION`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `DIRECTED_PATH_AUDIT`
- **Question:** Is the ordered tag sequence [TK-243 -> V-363] a valid traversable directed process path where every consecutive pair is joined by a solid process pipe in that direction and no valve along the path is closed?
- **Ground Truth:** `{"path_valid": false}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_easy_73.png`
- **Predicted JSON:** `{"path_valid": true}` (raw: `{
  "path_valid": true
}`)

## Case 5: `pid_easy_73__isolation_valve_id` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `ISOLATION_VALVE_ID`
- **Question:** Identify all currently open manual isolation valves (gate or ball valves) whose individual closure alone completely disconnects directed process flow from TK-243 to TK-244. Return an empty list if none qualify or if TK-244 is already unreachable.
- **Ground Truth:** `{"critical_valves": []}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_easy_73.png`
- **Predicted JSON:** `{"critical_valves": ["V-363"]}` (raw: `{
  "critical_valves": [
    "V-363"
  ]
}`)

## Case 6: `pid_easy_73__valve_fault_impact` (`MULTI_HOP_REASONING_ERROR`)
- **Model:** `gemini-3.5-flash-lite` | **Tier:** `EASY` | **Task:** `VALVE_FAULT_IMPACT`
- **Question:** Suppose valve V-364 is forced CLOSED while all other displayed valve states remain unchanged. Which equipment units from [P-547, P-548, P-549, TK-244, VES-237, VES-238] remain reachable via directed process pipes from TK-243?
- **Ground Truth:** `{"reachable_vessels": []}`
- **Image:** `outputs\diagrams\pid_all_73\base\pid_easy_73.png`
- **Predicted JSON:** `{"reachable_vessels": ["P-548", "P-549", "TK-244", "VES-237", "VES-238"]}` (raw: `{"reachable_vessels": ["P-548", "P-549", "TK-244", "VES-237", "VES-238"]}`)

