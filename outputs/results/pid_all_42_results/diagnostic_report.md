# ValveCheck Diagnostic Evaluation Report

## 1. Executive Leaderboard

| Model | Overall Acc | Easy | Medium | Hard | CFS | Stubbornness | Blind Acc | Visual Gain | JSON Compliance |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `gemini-3.5-flash-lite` | 61.9% | 85.7% | 50.0% | 50.0% | 33.3% | 66.7% | 52.4% | +9.5% | 100.0% |

## 2. Per-Task-Type Breakdown

| Model | FLOW_REACHABILITY | ISOLATION_VALVE_ID | VALVE_FAULT_IMPACT | SIGNAL_VS_FLUID_DISCRIMINATION | DIRECTED_PATH_AUDIT |
| --- | --- | --- | --- | --- | --- |
| `gemini-3.5-flash-lite` | 66.7% | 50.0% | 33.3% | 83.3% | 66.7% |

## 3. Counterfactual Vulnerability by Edit Class

| Model | Edit Type | Pairs | CFS | Stubbornness Rate |
| --- | --- | --- | --- | --- |
| `gemini-3.5-flash-lite` | `VALVE_STATE_FLIP` | 3 | 33.3% | 66.7% |

## 4. Error Taxonomy Breakdown

| Model | JSON_PARSE_ERROR | VISUAL_BLINDNESS_VALVE | VISUAL_BLINDNESS_DIRECTION | SIGNAL_FLUID_CONFUSION | MULTI_HOP_REASONING_ERROR |
| --- | --- | --- | --- | --- | --- |
| `gemini-3.5-flash-lite` | 0 | 2 | 1 | 1 | 5 |

## 5. Key Engineering Findings

- Highest overall multimodal primary score: `gemini-3.5-flash-lite` (61.9%).
- `gemini-3.5-flash-lite` Counterfactual Flip Sensitivity (CFS): 33.3%, Stubbornness Rate: 66.7%.

## 6. Diagnostic Charts

![fig1_accuracy_by_difficulty](charts/fig1_accuracy_by_difficulty.png)
![fig2_counterfactual_sensitivity](charts/fig2_counterfactual_sensitivity.png)
![fig3_accuracy_vs_crossings](charts/fig3_accuracy_vs_crossings.png)
![fig4_multimodal_vs_blind](charts/fig4_multimodal_vs_blind.png)
