# Generated results — SYNTHETIC DEMO DATA — not real observations

Produced by `portpulse run report`. Do not edit by hand.

> **Every number below comes from fictional, generated data.** They show that the software works; they say nothing about the Port of New York and New Jersey.

## AIS quality checks

| check_number | flag | policy | rows_flagged | rate |
|---|---|---|---|---|
| 1 | invalid_coordinates | exclude | 189 | 0.001 |
| 2 | bad_timestamp | exclude | 213 | 0.001 |
| 3 | duplicate | exclude | 1890 | 0.009 |
| 4 | out_of_order | flag_only | 153 | 0.001 |
| 5 | implied_speed | flag_only | 0 | 0.000 |
| 6 | gap_before | flag_only | 1334 | 0.007 |
| 7 | identifier_inconsistent | flag_only | 115 | 0.001 |
| 8 | position_spike | exclude | 383 | 0.002 |
| 9 | conflicting_position | exclude | 398 | 0.002 |
| 10 | invalid_sog | value_nulled | 214 | 0.001 |
| 10 | invalid_heading | value_nulled | 409 | 0.002 |
| - | excluded_total | exclude | 3072 | 0.015 |

## Cohort flow

| stage | vessels | observations | note |
|---|---|---|---|
| 1_all_ais_records | 48 | 199761 | as delivered; vessels = distinct MMSI |
| 2_usable_after_quality_exclusions | 47 | 196689 | excluding rows unusable for kinematics |
| 3_linked_to_registry | 46 | 192997 | MMSI valid in registry at timestamp |
| 4_status_verified_container | 36 | 153388 | classification status |
| 4_status_probable_container | 3 | 13851 | classification status |
| 4_status_ambiguous | 2 | 8797 | classification status |
| 4_status_verified_non_container | 5 | 16961 | classification status |
| 4_status_unknown | 1 | 3692 | classification status |
| 5_primary_cohort | 36 | 153388 | verified_container |
| 5_sensitivity_cohort | 3 | 13851 | probable_container (analysed separately) |

## Visit eligibility

| classification_status | primary_eligible | exclusion_reason | visits |
|---|---|---|---|
| ambiguous | False | vessel_status_ambiguous | 28 |
| probable_container | False | vessel_status_probable_container | 46 |
| unknown | False | vessel_status_unknown | 10 |
| verified_container | False | arrival_interval_too_wide | 52 |
| verified_container | False | entry_interval_too_wide | 14 |
| verified_container | False | entry_not_observed | 1 |
| verified_container | True |  | 426 |
| verified_non_container | False | vessel_status_verified_non_container | 75 |

## Event validation by type (vs synthetic ground truth)

| event_type | true_positives | false_positives | false_negatives | precision | recall | abs_error_min_mean | abs_error_min_median | abs_error_min_p90 | abs_error_min_max | truth_within_plausible_interval |
|---|---|---|---|---|---|---|---|---|---|---|
| anchorage_end | 197 | 0 | 17 | 1.000 | 0.921 | 3.037 | 1.704 | 5.915 | 56.159 | 1.000 |
| anchorage_start | 196 | 1 | 18 | 0.995 | 0.916 | 2.713 | 1.470 | 6.148 | 37.895 | 1.000 |
| berth_departure | 492 | 0 | 0 | 1.000 | 1.000 | 2.432 | 1.387 | 5.804 | 14.703 | 1.000 |
| harbor_entry | 492 | 0 | 0 | 1.000 | 1.000 | 0.433 | 0.115 | 0.323 | 30.788 | 1.000 |
| harbor_exit | 492 | 0 | 0 | 1.000 | 1.000 | 0.076 | 0.063 | 0.153 | 0.344 | 1.000 |
| terminal_arrival | 487 | 6 | 5 | 0.988 | 0.990 | 4.706 | 1.829 | 9.427 | 57.431 | 1.000 |

## Event validation by quality status

| quality_status | true_positives | false_positives | false_negatives | precision | recall | abs_error_min_mean | abs_error_min_median | abs_error_min_p90 | abs_error_min_max | truth_within_plausible_interval |
|---|---|---|---|---|---|---|---|---|---|---|
| ok | 2279 | 0 | 0 | 1.000 | 1.000 | 1.378 | 0.361 | 4.226 | 13.826 | 1.000 |
| start_unobserved | 0 | 1 | 0 | 0.000 |  |  |  |  |  |  |
| uncertain_gap | 77 | 6 | 0 | 0.928 | 1.000 | 22.447 | 17.921 | 47.584 | 57.431 | 1.000 |

## Target validation

| data_quality_category | visits | target_mae_hours | target_p90_abs_error_hours | target_max_abs_error_hours | true_within_bounds | terminal_correct |
|---|---|---|---|---|---|---|
| high | 332 | 0.022 | 0.047 | 0.074 | 1.000 | 1.000 |
| medium | 94 | 0.095 | 0.155 | 0.207 | 1.000 | 1.000 |

## Feature availability audit

| feature_name | availability_class | rows_checked | rows_violating | eligible | in_model |
|---|---|---|---|---|---|
| vessel_length_m | static_attribute | 0 | 0 | True | True |
| vessel_beam_m | static_attribute | 0 | 0 | True | True |
| vessel_capacity_teu | static_attribute | 0 | 0 | True | True |
| vessel_draft_m | static_attribute | 0 | 0 | True | False |
| arrival_hour_sin | at_prediction_time | 426 | 0 | True | True |
| arrival_hour_cos | at_prediction_time | 426 | 0 | True | True |
| day_of_week | at_prediction_time | 426 | 0 | True | True |
| month | at_prediction_time | 426 | 0 | True | False |
| season | at_prediction_time | 426 | 0 | True | False |
| verified_arrivals_last_3h | lagged_observation | 425 | 0 | True | True |
| verified_arrivals_last_6h | lagged_observation | 425 | 0 | True | True |
| verified_arrivals_last_12h | lagged_observation | 425 | 0 | True | True |
| verified_arrivals_last_24h | lagged_observation | 425 | 0 | True | True |
| recent_arrival_interval_minutes | lagged_observation | 425 | 0 | True | True |
| current_anchorage_vessel_count | lagged_observation | 420 | 0 | True | True |
| in_harbor_not_at_berth_count | lagged_observation | 420 | 0 | True | True |
| berth_confirmed_count_total | lagged_observation | 420 | 0 | True | True |
| berth_confirmed_count_bayonne | lagged_observation | 420 | 0 | True | True |
| berth_confirmed_count_howland_hook | lagged_observation | 420 | 0 | True | True |
| berth_confirmed_count_newark_elizabeth | lagged_observation | 420 | 0 | True | True |
| wind_speed_at_arrival | lagged_observation | 426 | 0 | True | True |
| wind_dir_sin_at_arrival | lagged_observation | 426 | 0 | True | True |
| wind_dir_cos_at_arrival | lagged_observation | 426 | 0 | True | True |
| visibility_at_arrival | lagged_observation | 426 | 0 | True | True |
| precipitation_at_arrival | lagged_observation | 426 | 0 | True | True |
| terminal_id | post_prediction | 426 | 426 | False | False |

## Chronological splits

| split | visits | purged | first_prediction_utc | last_prediction_utc | last_label_available_utc |
|---|---|---|---|---|---|
| train | 234 | 0 | 2031-01-06 00:37:06+00:00 | 2031-03-29 08:38:54+00:00 | 2031-03-29 12:44:07+00:00 |
| validation | 64 | 1 | 2031-03-29 13:38:17+00:00 | 2031-04-18 22:16:42+00:00 | 2031-04-19 15:56:15+00:00 |
| calibration | 51 | 2 | 2031-04-19 11:18:34+00:00 | 2031-05-05 23:56:31+00:00 | 2031-05-06 09:12:40+00:00 |
| test | 77 | 0 | 2031-05-05 23:59:06+00:00 | 2031-06-04 11:14:19+00:00 | 2031-06-04 15:01:49+00:00 |

## Target summary (development periods only)

| split | n | mean_hours | median_hours | p90_hours | max_hours | skewness | share_over_12h |
|---|---|---|---|---|---|---|---|
| train | 234 | 5.856 | 2.578 | 15.982 | 36.529 | 2.253 | 0.141 |
| validation | 64 | 8.452 | 2.801 | 21.282 | 53.095 | 2.074 | 0.250 |
| calibration | 51 | 5.059 | 3.635 | 10.679 | 14.422 | 0.844 | 0.059 |

## Held-out test metrics (hours)

| experiment | model | n | mae | median_ae | rmse | p90_ae | mae_vs_elapsed_lower_hours | mae_vs_elapsed_upper_hours |
|---|---|---|---|---|---|---|---|---|
| destination_unknown | A_global_median | 77 | 4.498 | 0.636 | 9.127 | 17.713 | 4.526 | 4.487 |
| destination_unknown | B_grouped_median | 77 | 4.533 | 0.847 | 9.113 | 17.740 | 4.555 | 4.524 |
| destination_unknown | C_ridge | 77 | 4.895 | 2.410 | 7.949 | 14.330 | 4.929 | 4.872 |
| destination_unknown | D_hist_gradient_boosting | 77 | 5.080 | 2.760 | 8.087 | 14.138 | 5.106 | 5.066 |
| destination_unknown | E_lightgbm | 77 | 5.065 | 2.433 | 8.281 | 13.507 | 5.088 | 5.058 |
| destination_known_oracle | A_global_median | 77 | 4.498 | 0.636 | 9.127 | 17.713 | 4.526 | 4.487 |
| destination_known_oracle | B_grouped_median | 77 | 4.456 | 0.524 | 7.885 | 14.502 | 4.480 | 4.460 |
| destination_known_oracle | C_ridge | 77 | 4.501 | 2.633 | 6.849 | 11.208 | 4.520 | 4.492 |
| destination_known_oracle | D_hist_gradient_boosting | 77 | 3.968 | 2.305 | 6.188 | 9.903 | 3.994 | 3.952 |
| destination_known_oracle | E_lightgbm | 77 | 3.966 | 1.889 | 6.268 | 10.307 | 3.996 | 3.954 |

## Bootstrap intervals for MAE and MAE differences

| experiment | cluster | quantity | estimate | ci_low | ci_high | n_clusters |
|---|---|---|---|---|---|---|
| destination_unknown | calendar_week | MAE[A_global_median] | 4.498 | 2.073 | 6.579 | 5 |
| destination_unknown | calendar_week | MAE[B_grouped_median] | 4.533 | 2.166 | 6.559 | 5 |
| destination_unknown | calendar_week | MAE[C_ridge] | 4.895 | 2.654 | 7.478 | 5 |
| destination_unknown | calendar_week | MAE[D_hist_gradient_boosting] | 5.080 | 2.773 | 7.438 | 5 |
| destination_unknown | calendar_week | MAE[E_lightgbm] | 5.065 | 2.579 | 7.760 | 5 |
| destination_unknown | calendar_week | MAE[B_grouped_median] - MAE[A_global_median] | 0.035 | -0.028 | 0.104 | 5 |
| destination_unknown | calendar_week | MAE[C_ridge] - MAE[A_global_median] | 0.397 | -0.678 | 1.170 | 5 |
| destination_unknown | calendar_week | MAE[D_hist_gradient_boosting] - MAE[A_global_median] | 0.582 | -0.293 | 1.297 | 5 |
| destination_unknown | calendar_week | MAE[E_lightgbm] - MAE[A_global_median] | 0.567 | -0.570 | 1.420 | 5 |
| destination_unknown | calendar_week | MAE[C_ridge] - MAE[B_grouped_median] | 0.362 | -0.724 | 1.145 | 5 |
| destination_unknown | calendar_week | MAE[D_hist_gradient_boosting] - MAE[B_grouped_median] | 0.547 | -0.341 | 1.269 | 5 |
| destination_unknown | calendar_week | MAE[E_lightgbm] - MAE[B_grouped_median] | 0.532 | -0.618 | 1.395 | 5 |
| destination_unknown | calendar_week | MAE[D_hist_gradient_boosting] - MAE[C_ridge] | 0.185 | -0.127 | 0.741 | 5 |
| destination_unknown | calendar_week | MAE[E_lightgbm] - MAE[C_ridge] | 0.170 | -0.128 | 0.423 | 5 |
| destination_unknown | calendar_week | MAE[E_lightgbm] - MAE[D_hist_gradient_boosting] | -0.015 | -0.475 | 0.378 | 5 |
| destination_unknown | vessel | MAE[A_global_median] | 4.498 | 2.913 | 6.178 | 35 |
| destination_unknown | vessel | MAE[B_grouped_median] | 4.533 | 2.945 | 6.261 | 35 |
| destination_unknown | vessel | MAE[C_ridge] | 4.895 | 3.676 | 6.276 | 35 |
| destination_unknown | vessel | MAE[D_hist_gradient_boosting] | 5.080 | 3.924 | 6.489 | 35 |
| destination_unknown | vessel | MAE[E_lightgbm] | 5.065 | 3.842 | 6.566 | 35 |
| destination_unknown | vessel | MAE[B_grouped_median] - MAE[A_global_median] | 0.035 | -0.074 | 0.156 | 35 |
| destination_unknown | vessel | MAE[C_ridge] - MAE[A_global_median] | 0.397 | -0.255 | 1.078 | 35 |
| destination_unknown | vessel | MAE[D_hist_gradient_boosting] - MAE[A_global_median] | 0.582 | -0.235 | 1.467 | 35 |
| destination_unknown | vessel | MAE[E_lightgbm] - MAE[A_global_median] | 0.567 | -0.191 | 1.357 | 35 |
| destination_unknown | vessel | MAE[C_ridge] - MAE[B_grouped_median] | 0.362 | -0.285 | 1.043 | 35 |
| destination_unknown | vessel | MAE[D_hist_gradient_boosting] - MAE[B_grouped_median] | 0.547 | -0.269 | 1.432 | 35 |
| destination_unknown | vessel | MAE[E_lightgbm] - MAE[B_grouped_median] | 0.532 | -0.214 | 1.319 | 35 |
| destination_unknown | vessel | MAE[D_hist_gradient_boosting] - MAE[C_ridge] | 0.185 | -0.217 | 0.572 | 35 |
| destination_unknown | vessel | MAE[E_lightgbm] - MAE[C_ridge] | 0.170 | -0.118 | 0.446 | 35 |
| destination_unknown | vessel | MAE[E_lightgbm] - MAE[D_hist_gradient_boosting] | -0.015 | -0.285 | 0.229 | 35 |
| destination_known_oracle | calendar_week | MAE[A_global_median] | 4.498 | 2.073 | 6.579 | 5 |
| destination_known_oracle | calendar_week | MAE[B_grouped_median] | 4.456 | 2.744 | 5.670 | 5 |
| destination_known_oracle | calendar_week | MAE[C_ridge] | 4.501 | 2.621 | 6.420 | 5 |
| destination_known_oracle | calendar_week | MAE[D_hist_gradient_boosting] | 3.968 | 2.675 | 5.152 | 5 |
| destination_known_oracle | calendar_week | MAE[E_lightgbm] | 3.966 | 2.815 | 5.017 | 5 |
| destination_known_oracle | calendar_week | MAE[B_grouped_median] - MAE[A_global_median] | -0.042 | -1.056 | 0.863 | 5 |
| destination_known_oracle | calendar_week | MAE[C_ridge] - MAE[A_global_median] | 0.003 | -0.539 | 0.606 | 5 |
| destination_known_oracle | calendar_week | MAE[D_hist_gradient_boosting] - MAE[A_global_median] | -0.530 | -1.609 | 0.659 | 5 |
| destination_known_oracle | calendar_week | MAE[E_lightgbm] - MAE[A_global_median] | -0.532 | -1.693 | 0.769 | 5 |
| destination_known_oracle | calendar_week | MAE[C_ridge] - MAE[B_grouped_median] | 0.045 | -1.178 | 1.047 | 5 |
| destination_known_oracle | calendar_week | MAE[D_hist_gradient_boosting] - MAE[B_grouped_median] | -0.489 | -1.142 | 0.010 | 5 |
| destination_known_oracle | calendar_week | MAE[E_lightgbm] - MAE[B_grouped_median] | -0.490 | -1.230 | 0.112 | 5 |
| destination_known_oracle | calendar_week | MAE[D_hist_gradient_boosting] - MAE[C_ridge] | -0.533 | -1.520 | 0.431 | 5 |
| destination_known_oracle | calendar_week | MAE[E_lightgbm] - MAE[C_ridge] | -0.535 | -1.561 | 0.346 | 5 |
| destination_known_oracle | calendar_week | MAE[E_lightgbm] - MAE[D_hist_gradient_boosting] | -0.001 | -0.194 | 0.150 | 5 |
| destination_known_oracle | vessel | MAE[A_global_median] | 4.498 | 2.913 | 6.178 | 35 |
| destination_known_oracle | vessel | MAE[B_grouped_median] | 4.456 | 3.028 | 6.010 | 35 |
| destination_known_oracle | vessel | MAE[C_ridge] | 4.501 | 3.468 | 5.654 | 35 |
| destination_known_oracle | vessel | MAE[D_hist_gradient_boosting] | 3.968 | 3.111 | 5.060 | 35 |
| destination_known_oracle | vessel | MAE[E_lightgbm] | 3.966 | 3.055 | 5.132 | 35 |
| destination_known_oracle | vessel | MAE[B_grouped_median] - MAE[A_global_median] | -0.042 | -0.618 | 0.519 | 35 |
| destination_known_oracle | vessel | MAE[C_ridge] - MAE[A_global_median] | 0.003 | -0.793 | 0.765 | 35 |
| destination_known_oracle | vessel | MAE[D_hist_gradient_boosting] - MAE[A_global_median] | -0.530 | -1.582 | 0.521 | 35 |
| destination_known_oracle | vessel | MAE[E_lightgbm] - MAE[A_global_median] | -0.532 | -1.565 | 0.396 | 35 |
| destination_known_oracle | vessel | MAE[C_ridge] - MAE[B_grouped_median] | 0.045 | -0.632 | 0.757 | 35 |
| destination_known_oracle | vessel | MAE[D_hist_gradient_boosting] - MAE[B_grouped_median] | -0.489 | -1.445 | 0.506 | 35 |
| destination_known_oracle | vessel | MAE[E_lightgbm] - MAE[B_grouped_median] | -0.490 | -1.375 | 0.451 | 35 |
| destination_known_oracle | vessel | MAE[D_hist_gradient_boosting] - MAE[C_ridge] | -0.533 | -1.089 | -0.038 | 35 |
| destination_known_oracle | vessel | MAE[E_lightgbm] - MAE[C_ridge] | -0.535 | -1.064 | -0.063 | 35 |
| destination_known_oracle | vessel | MAE[E_lightgbm] - MAE[D_hist_gradient_boosting] | -0.001 | -0.343 | 0.318 | 35 |

## Prediction-interval coverage on the test period

| experiment | method | role | period | nominal_coverage | n | empirical_coverage | mean_width_hours | median_width_hours |
|---|---|---|---|---|---|---|---|---|
| destination_unknown | split_conformal_log_residuals | primary | test_all | 0.900 | 77 | 0.636 | 11.102 | 9.153 |
| destination_unknown | split_conformal_log_residuals | primary | test_first_half | 0.900 | 39 | 0.487 | 11.451 | 10.213 |
| destination_unknown | split_conformal_log_residuals | primary | test_second_half | 0.900 | 38 | 0.789 | 10.744 | 8.969 |
| destination_unknown | split_conformal_hours_residuals | sensitivity | test_all | 0.900 | 77 | 0.740 | 10.068 | 9.872 |
| destination_unknown | split_conformal_hours_residuals | sensitivity | test_first_half | 0.900 | 39 | 0.667 | 10.180 | 10.444 |
| destination_unknown | split_conformal_hours_residuals | sensitivity | test_second_half | 0.900 | 38 | 0.816 | 9.954 | 9.772 |
| destination_known_oracle | split_conformal_log_residuals | primary | test_all | 0.900 | 77 | 0.818 | 12.316 | 10.151 |
| destination_known_oracle | split_conformal_log_residuals | primary | test_first_half | 0.900 | 39 | 0.846 | 13.805 | 10.151 |
| destination_known_oracle | split_conformal_log_residuals | primary | test_second_half | 0.900 | 38 | 0.789 | 10.788 | 10.078 |
| destination_known_oracle | split_conformal_hours_residuals | sensitivity | test_all | 0.900 | 77 | 0.779 | 11.374 | 11.079 |
| destination_known_oracle | split_conformal_hours_residuals | sensitivity | test_first_half | 0.900 | 39 | 0.769 | 11.572 | 11.079 |
| destination_known_oracle | split_conformal_hours_residuals | sensitivity | test_second_half | 0.900 | 38 | 0.789 | 11.171 | 11.043 |

## SHAP stability (early vs late development period)

| experiment | feature | rank_early | rank_late | spearman_rank_correlation |
|---|---|---|---|---|
| destination_unknown | vessel_length_m | 11.000 | 10.000 | 0.971 |
| destination_unknown | vessel_beam_m | 17.000 | 17.000 | 0.971 |
| destination_unknown | vessel_capacity_teu | 22.000 | 22.000 | 0.971 |
| destination_unknown | arrival_hour_sin | 6.000 | 4.000 | 0.971 |
| destination_unknown | arrival_hour_cos | 14.000 | 15.000 | 0.971 |
| destination_unknown | day_of_week | 2.000 | 2.000 | 0.971 |
| destination_unknown | verified_arrivals_last_3h | 15.000 | 14.000 | 0.971 |
| destination_unknown | verified_arrivals_last_6h | 4.000 | 5.000 | 0.971 |
| destination_unknown | verified_arrivals_last_12h | 9.000 | 9.000 | 0.971 |
| destination_unknown | verified_arrivals_last_24h | 12.000 | 13.000 | 0.971 |
| destination_unknown | recent_arrival_interval_minutes | 1.000 | 1.000 | 0.971 |
| destination_unknown | current_anchorage_vessel_count | 3.000 | 3.000 | 0.971 |
| destination_unknown | in_harbor_not_at_berth_count | 13.000 | 16.000 | 0.971 |
| destination_unknown | berth_confirmed_count_total | 10.000 | 8.000 | 0.971 |
| destination_unknown | berth_confirmed_count_bayonne | 19.000 | 18.000 | 0.971 |
| destination_unknown | berth_confirmed_count_howland_hook | 20.000 | 21.000 | 0.971 |
| destination_unknown | berth_confirmed_count_newark_elizabeth | 18.000 | 19.000 | 0.971 |
| destination_unknown | wind_speed_at_arrival | 5.000 | 6.000 | 0.971 |
| destination_unknown | wind_dir_sin_at_arrival | 16.000 | 12.000 | 0.971 |
| destination_unknown | wind_dir_cos_at_arrival | 7.000 | 7.000 | 0.971 |
| destination_unknown | visibility_at_arrival | 8.000 | 11.000 | 0.971 |
| destination_unknown | precipitation_at_arrival | 21.000 | 20.000 | 0.971 |
| destination_known_oracle | vessel_length_m | 19.000 | 18.000 | 0.975 |
| destination_known_oracle | vessel_beam_m | 22.000 | 22.000 | 0.975 |
| destination_known_oracle | vessel_capacity_teu | 25.000 | 25.000 | 0.975 |
| destination_known_oracle | arrival_hour_sin | 10.000 | 7.000 | 0.975 |
| destination_known_oracle | arrival_hour_cos | 14.000 | 17.000 | 0.975 |
| destination_known_oracle | day_of_week | 4.000 | 2.000 | 0.975 |
| destination_known_oracle | verified_arrivals_last_3h | 13.000 | 11.000 | 0.975 |
| destination_known_oracle | verified_arrivals_last_6h | 20.000 | 20.000 | 0.975 |
| destination_known_oracle | verified_arrivals_last_12h | 7.000 | 9.000 | 0.975 |
| destination_known_oracle | verified_arrivals_last_24h | 11.000 | 10.000 | 0.975 |
| destination_known_oracle | recent_arrival_interval_minutes | 2.000 | 4.000 | 0.975 |
| destination_known_oracle | current_anchorage_vessel_count | 3.000 | 3.000 | 0.975 |
| destination_known_oracle | in_harbor_not_at_berth_count | 12.000 | 14.000 | 0.975 |
| destination_known_oracle | berth_confirmed_count_total | 15.000 | 13.000 | 0.975 |
| destination_known_oracle | berth_confirmed_count_bayonne | 5.000 | 6.000 | 0.975 |
| destination_known_oracle | berth_confirmed_count_howland_hook | 17.000 | 19.000 | 0.975 |
| destination_known_oracle | berth_confirmed_count_newark_elizabeth | 16.000 | 15.000 | 0.975 |
| destination_known_oracle | wind_speed_at_arrival | 18.000 | 16.000 | 0.975 |
| destination_known_oracle | wind_dir_sin_at_arrival | 6.000 | 5.000 | 0.975 |
| destination_known_oracle | wind_dir_cos_at_arrival | 8.000 | 8.000 | 0.975 |
| destination_known_oracle | visibility_at_arrival | 9.000 | 12.000 | 0.975 |
| destination_known_oracle | precipitation_at_arrival | 24.000 | 24.000 | 0.975 |
| destination_known_oracle | terminal_id_bayonne | 1.000 | 1.000 | 0.975 |
| destination_known_oracle | terminal_id_howland_hook | 23.000 | 23.000 | 0.975 |
| destination_known_oracle | terminal_id_newark_elizabeth | 21.000 | 21.000 | 0.975 |

## Simulation: arrival-process check

| n_arrivals | mean_interarrival_hours | interarrival_cv | ks_exponential_p | daily_count_dispersion_index | hour_of_day_uniformity_p | homogeneous_poisson_plausible | verdict | fitted_process | simultaneous_arrival_pairs | visits_dropped_no_terminal |
|---|---|---|---|---|---|---|---|---|---|---|
| 492 | 7.305 | 0.923 | 0.030 | 0.987 | 0.000 | False | rejected | nonhomogeneous_poisson_hour_of_day_profile | 0 | 0 |

## Simulation: service-time fit

| n | n_invalid_dropped | mu_log | sigma_log | mean_hours | median_hours | ks_lognormal_p | source |
|---|---|---|---|---|---|---|---|
| 491 | 2 | 2.590 | 0.388 | 14.367 | 13.325 | 0.787 | AIS-inferred berth occupancy (stationary in a berth zone), not measured cargo-handling time |

## Simulation: modelled berths

| terminal_id | modelled_berths | capacity_basis |
|---|---|---|
| bayonne | 1 | observed_peak_concurrent_occupancy |
| howland_hook | 1 | observed_peak_concurrent_occupancy |
| newark_elizabeth | 3 | observed_peak_concurrent_occupancy |

## Simulation: scenario results

| scenario | replications | mean_queue_wait_hours | mean_queue_wait_hours_ci_low | mean_queue_wait_hours_ci_high | median_queue_wait_hours | p90_queue_wait_hours | mean_queue_length | maximum_queue_length | berth_utilization | vessels_completed | unfinished_vessels |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A_baseline_empirical_replay | 30 | 2.385 | 2.266 | 2.504 | 0.000 | 8.659 | 0.323 | 4.033 | 0.391 | 479.867 | 0.133 |
| B_arrival_smoothing | 30 | 1.359 | 1.260 | 1.458 | 0.000 | 3.396 | 0.185 | 2.833 | 0.391 | 480.867 | 0.133 |
| E_disruption | 30 | 2.401 | 2.281 | 2.521 | 0.000 | 8.715 | 0.326 | 4.033 | 0.391 | 479.867 | 0.133 |
| C_capacity_plus_1_bayonne | 30 | 0.894 | 0.833 | 0.956 | 0.000 | 2.744 | 0.121 | 3.667 | 0.326 | 479.867 | 0.133 |
| C_capacity_plus_1_howland_hook | 30 | 2.145 | 2.029 | 2.260 | 0.000 | 7.621 | 0.291 | 3.800 | 0.326 | 479.867 | 0.133 |
| C_capacity_plus_1_newark_elizabeth | 30 | 1.953 | 1.847 | 2.059 | 0.000 | 6.610 | 0.265 | 3.567 | 0.326 | 479.867 | 0.133 |
| D_service_sigma_0.2 | 30 | 2.131 | 2.082 | 2.180 | 0.000 | 8.427 | 0.289 | 3.767 | 0.391 | 479.967 | 0.033 |
| D_service_sigma_0.6 | 30 | 2.937 | 2.684 | 3.190 | 0.000 | 9.899 | 0.399 | 4.667 | 0.391 | 479.633 | 0.367 |
| S_pooled_homogeneous_berths | 30 | 0.199 | 0.176 | 0.222 | 0.000 | 0.000 | 0.027 | 3.433 | 0.391 | 479.867 | 0.133 |
| A2_fitted_stochastic_arrivals | 30 | 2.328 | 2.108 | 2.547 | 0.000 | 8.416 | 0.318 | 4.633 | 0.392 | 480.400 | 0.067 |
| A3_synthetic_illustrative_poisson | 30 | 2.337 | 2.110 | 2.564 | 0.000 | 8.347 | 0.317 | 4.733 | 0.389 | 477.067 | 0.100 |
| sens_A_service_x0.8 | 30 | 1.303 | 1.237 | 1.368 | 0.000 | 4.533 | 0.177 | 3.233 | 0.312 | 479.967 | 0.033 |
| sens_B_service_x0.8 | 30 | 0.653 | 0.600 | 0.706 | 0.000 | 0.026 | 0.089 | 2.367 | 0.313 | 480.967 | 0.033 |
| sens_A_service_x0.9 | 30 | 1.785 | 1.696 | 1.875 | 0.000 | 6.510 | 0.242 | 3.700 | 0.352 | 479.933 | 0.067 |
| sens_B_service_x0.9 | 30 | 0.961 | 0.887 | 1.036 | 0.000 | 1.235 | 0.131 | 2.600 | 0.352 | 480.933 | 0.067 |
| sens_A_service_x1.0 | 30 | 2.385 | 2.266 | 2.504 | 0.000 | 8.659 | 0.323 | 4.033 | 0.391 | 479.867 | 0.133 |
| sens_B_service_x1.0 | 30 | 1.359 | 1.260 | 1.458 | 0.000 | 3.396 | 0.185 | 2.833 | 0.391 | 480.867 | 0.133 |
| sens_A_service_x1.1 | 30 | 3.130 | 2.981 | 3.280 | 0.000 | 11.273 | 0.425 | 4.700 | 0.430 | 479.767 | 0.233 |
| sens_B_service_x1.1 | 30 | 1.877 | 1.745 | 2.008 | 0.000 | 5.685 | 0.255 | 3.200 | 0.430 | 480.800 | 0.200 |

## Simulation: paired differences vs baseline

| scenario | metric | mean_difference | ci_low | ci_high | replications |
|---|---|---|---|---|---|
| B_arrival_smoothing | mean_queue_wait_hours | -1.025 | -1.080 | -0.970 | 30 |
| B_arrival_smoothing | median_queue_wait_hours | 0.000 | 0.000 | 0.000 | 30 |
| B_arrival_smoothing | p90_queue_wait_hours | -5.262 | -5.610 | -4.914 | 30 |
| B_arrival_smoothing | mean_queue_length | -0.139 | -0.146 | -0.131 | 30 |
| B_arrival_smoothing | maximum_queue_length | -1.200 | -1.516 | -0.884 | 30 |
| B_arrival_smoothing | berth_utilization | 0.000 | 0.000 | 0.000 | 30 |
| B_arrival_smoothing | vessels_completed | 1.000 | 1.000 | 1.000 | 30 |
| B_arrival_smoothing | unfinished_vessels | 0.000 | 0.000 | 0.000 | 30 |
| E_disruption | mean_queue_wait_hours | 0.016 | 0.011 | 0.022 | 30 |
| E_disruption | median_queue_wait_hours | 0.000 | 0.000 | 0.000 | 30 |
| E_disruption | p90_queue_wait_hours | 0.057 | 0.007 | 0.106 | 30 |
| E_disruption | mean_queue_length | 0.002 | 0.001 | 0.003 | 30 |
| E_disruption | maximum_queue_length | 0.000 | 0.000 | 0.000 | 30 |
| E_disruption | berth_utilization | 0.000 | 0.000 | 0.000 | 30 |
| E_disruption | vessels_completed | 0.000 | 0.000 | 0.000 | 30 |
| E_disruption | unfinished_vessels | 0.000 | 0.000 | 0.000 | 30 |
| C_capacity_plus_1_bayonne | mean_queue_wait_hours | -1.490 | -1.582 | -1.399 | 30 |
| C_capacity_plus_1_bayonne | median_queue_wait_hours | 0.000 | 0.000 | 0.000 | 30 |
| C_capacity_plus_1_bayonne | p90_queue_wait_hours | -5.914 | -6.330 | -5.499 | 30 |
| C_capacity_plus_1_bayonne | mean_queue_length | -0.202 | -0.215 | -0.190 | 30 |
| C_capacity_plus_1_bayonne | maximum_queue_length | -0.367 | -0.596 | -0.137 | 30 |
| C_capacity_plus_1_bayonne | berth_utilization | -0.065 | -0.066 | -0.065 | 30 |
| C_capacity_plus_1_bayonne | vessels_completed | 0.000 | 0.000 | 0.000 | 30 |
| C_capacity_plus_1_bayonne | unfinished_vessels | 0.000 | 0.000 | 0.000 | 30 |
| C_capacity_plus_1_howland_hook | mean_queue_wait_hours | -0.240 | -0.282 | -0.198 | 30 |
| C_capacity_plus_1_howland_hook | median_queue_wait_hours | 0.000 | 0.000 | 0.000 | 30 |
| C_capacity_plus_1_howland_hook | p90_queue_wait_hours | -1.038 | -1.258 | -0.817 | 30 |
| C_capacity_plus_1_howland_hook | mean_queue_length | -0.033 | -0.038 | -0.027 | 30 |
| C_capacity_plus_1_howland_hook | maximum_queue_length | -0.233 | -0.394 | -0.073 | 30 |
| C_capacity_plus_1_howland_hook | berth_utilization | -0.065 | -0.066 | -0.065 | 30 |
| C_capacity_plus_1_howland_hook | vessels_completed | 0.000 | 0.000 | 0.000 | 30 |
| C_capacity_plus_1_howland_hook | unfinished_vessels | 0.000 | 0.000 | 0.000 | 30 |
| C_capacity_plus_1_newark_elizabeth | mean_queue_wait_hours | -0.432 | -0.462 | -0.401 | 30 |
| C_capacity_plus_1_newark_elizabeth | median_queue_wait_hours | 0.000 | 0.000 | 0.000 | 30 |
| C_capacity_plus_1_newark_elizabeth | p90_queue_wait_hours | -2.048 | -2.317 | -1.779 | 30 |
| C_capacity_plus_1_newark_elizabeth | mean_queue_length | -0.059 | -0.063 | -0.054 | 30 |
| C_capacity_plus_1_newark_elizabeth | maximum_queue_length | -0.467 | -0.680 | -0.253 | 30 |
| C_capacity_plus_1_newark_elizabeth | berth_utilization | -0.065 | -0.066 | -0.065 | 30 |
| C_capacity_plus_1_newark_elizabeth | vessels_completed | 0.000 | 0.000 | 0.000 | 30 |
| C_capacity_plus_1_newark_elizabeth | unfinished_vessels | 0.000 | 0.000 | 0.000 | 30 |
| D_service_sigma_0.2 | mean_queue_wait_hours | -0.254 | -0.329 | -0.178 | 30 |
| D_service_sigma_0.2 | median_queue_wait_hours | 0.000 | 0.000 | 0.000 | 30 |
| D_service_sigma_0.2 | p90_queue_wait_hours | -0.232 | -0.515 | 0.051 | 30 |
| D_service_sigma_0.2 | mean_queue_length | -0.034 | -0.045 | -0.024 | 30 |
| D_service_sigma_0.2 | maximum_queue_length | -0.267 | -0.525 | -0.008 | 30 |
| D_service_sigma_0.2 | berth_utilization | 0.000 | -0.001 | 0.002 | 30 |
| D_service_sigma_0.2 | vessels_completed | 0.100 | -0.014 | 0.214 | 30 |
| D_service_sigma_0.2 | unfinished_vessels | -0.100 | -0.214 | 0.014 | 30 |
| D_service_sigma_0.6 | mean_queue_wait_hours | 0.552 | 0.404 | 0.701 | 30 |
| D_service_sigma_0.6 | median_queue_wait_hours | 0.000 | 0.000 | 0.000 | 30 |
| D_service_sigma_0.6 | p90_queue_wait_hours | 1.241 | 0.760 | 1.721 | 30 |
| D_service_sigma_0.6 | mean_queue_length | 0.075 | 0.055 | 0.095 | 30 |
| D_service_sigma_0.6 | maximum_queue_length | 0.633 | 0.384 | 0.883 | 30 |
| D_service_sigma_0.6 | berth_utilization | -0.000 | -0.002 | 0.002 | 30 |
| D_service_sigma_0.6 | vessels_completed | -0.233 | -0.394 | -0.073 | 30 |
| D_service_sigma_0.6 | unfinished_vessels | 0.233 | 0.073 | 0.394 | 30 |
| S_pooled_homogeneous_berths | mean_queue_wait_hours | -2.186 | -2.299 | -2.072 | 30 |
| S_pooled_homogeneous_berths | median_queue_wait_hours | 0.000 | 0.000 | 0.000 | 30 |
| S_pooled_homogeneous_berths | p90_queue_wait_hours | -8.659 | -9.094 | -8.223 | 30 |
| S_pooled_homogeneous_berths | mean_queue_length | -0.297 | -0.312 | -0.281 | 30 |
| S_pooled_homogeneous_berths | maximum_queue_length | -0.600 | -0.888 | -0.312 | 30 |
| S_pooled_homogeneous_berths | berth_utilization | -0.000 | -0.000 | 0.000 | 30 |
| S_pooled_homogeneous_berths | vessels_completed | 0.000 | 0.000 | 0.000 | 30 |
| S_pooled_homogeneous_berths | unfinished_vessels | 0.000 | 0.000 | 0.000 | 30 |

## Simulation: sensitivity to mean service time

| service_time_multiplier | metric | baseline_mean | baseline_utilization | smoothing_minus_baseline | ci_low | ci_high |
|---|---|---|---|---|---|---|
| 0.800 | mean_queue_wait_hours | 1.303 | 0.312 | -0.650 | -0.679 | -0.621 |
| 0.800 | p90_queue_wait_hours | 4.533 | 0.312 | -4.507 | -4.806 | -4.207 |
| 0.800 | unfinished_vessels | 0.033 | 0.312 | 0.000 | 0.000 | 0.000 |
| 0.900 | mean_queue_wait_hours | 1.785 | 0.352 | -0.824 | -0.865 | -0.782 |
| 0.900 | p90_queue_wait_hours | 6.510 | 0.352 | -5.275 | -5.562 | -4.987 |
| 0.900 | unfinished_vessels | 0.067 | 0.352 | 0.000 | 0.000 | 0.000 |
| 1.000 | mean_queue_wait_hours | 2.385 | 0.391 | -1.025 | -1.080 | -0.970 |
| 1.000 | p90_queue_wait_hours | 8.659 | 0.391 | -5.262 | -5.610 | -4.914 |
| 1.000 | unfinished_vessels | 0.133 | 0.391 | 0.000 | 0.000 | 0.000 |
| 1.100 | mean_queue_wait_hours | 3.130 | 0.430 | -1.254 | -1.319 | -1.189 |
| 1.100 | p90_queue_wait_hours | 11.273 | 0.430 | -5.588 | -5.990 | -5.185 |
| 1.100 | unfinished_vessels | 0.233 | 0.430 | -0.033 | -0.102 | 0.035 |

## Simulation: invariants

| invariant | runs_checked | runs_passing |
|---|---|---|
| service_never_starts_before_arrival | 270 | 270 |
| berth_capacity_never_exceeded | 270 | 270 |
| service_duration_non_negative | 270 | 270 |
| every_completed_vessel_released_its_berth | 270 | 270 |
| queue_length_never_negative | 270 | 270 |
| vessel_accounting_balances | 270 | 270 |
| events_in_order_per_vessel | 270 | 270 |

## Simulation: plausibility comparison

| quantity | value |
|---|---|
| simulated mean berth-queue wait (terminal-specific berths), hours | 2.385 |
| simulated p90 berth-queue wait, hours | 8.659 |
| AIS-inferred mean anchorage-polygon time per eligible visit, hours | 4.049 |
| AIS-inferred p90 anchorage-polygon time, hours | 15.560 |
| share of eligible visits with an inferred anchorage episode | 0.430 |
