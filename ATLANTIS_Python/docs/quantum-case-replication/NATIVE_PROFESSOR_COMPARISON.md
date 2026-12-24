# ATLANTIS same-host comparison

Median analysis seconds are shown as cold / warm. Dashes indicate missing measurements. Separate end-to-end timings and trial counts appear in the detailed comparison. All methods used the same ordered cohort and 200-update cutoff.

| Case | Starts | Original MATLAB | Previous Aer GPU | Native cuStateVec | MATLAB / native cold | TISON |
|---|---:|---:|---:|---:|---:|---|
| Colorectal control | 4 | 3.22 / 1.22 | 51.27 / — | 6.47 / 6.33 | 0.50× | Unavailable |
| Colorectal control | 16 | 7.26 / 4.79 | — | 8.49 / 8.80 | 0.86× | Unavailable |
| Colorectal control | 64 | 19.77 / 15.82 | — | 21.79 / 27.66 | 0.91× | Unavailable |
| Colorectal control | 128 | 40.32 / 36.42 | — | 22.81 / 22.37 | 1.77× | Unavailable |
| Colorectal control | 256 | 29.38 / 24.67 | — | 26.32 / 24.81 | 1.12× | Unavailable |
| Colorectal control | 512 | 76.85 / 99.94 | — | 24.99 / 27.63 | 3.08× | Unavailable |
| Colorectal control | 1,024 | Timed out | — | 48.07 / 28.29 | — | Unavailable |
| Colorectal control | 10,000 | Process failed | Earlier 240 s follow-up censored¹ | 29.25 / — | — | Unavailable |
| HCT-116 control | 4 | 2.98 / 1.05 | 45.25 / — | 6.89 / 7.59 | 0.43× | Unavailable |
| HCT-116 control | 16 | 7.00 / 4.37 | — | 16.15 / 16.33 | 0.43× | Unavailable |
| HCT-116 control | 64 | 17.53 / 14.65 | — | 19.13 / 18.15 | 0.92× | Unavailable |
| HCT-116 control | 128 | 13.76 / 16.66 | — | 21.31 / 21.77 | 0.65× | Unavailable |
| HCT-116 control | 256 | 27.70 / 23.41 | — | 29.33 / Timed out | 0.94× | Unavailable |
| HCT-116 control | 512 | 52.41 / 71.84 | — | 29.01 / 27.07 | 1.81× | Unavailable |
| HCT-116 control | 1,024 | 104.89 / 95.64 | — | 64.46 / 43.31 | 1.63× | Unavailable |
| HCT-116 control | 10,000 | Process failed | Earlier 240 s follow-up censored¹ | 28.63 / — | — | Unavailable |

¹ The previous support-split Aer work reached its run cap before a complete update. That older timeout used a different timing protocol and is excluded from numerical speed ratios.

- Colorectal control, 256 starts had 1 censored native warm trial. The medians use completed trials.
- HCT-116 control, 128 starts had 2 censored native cold trials. The medians use completed trials.
- HCT-116 control, 256 starts had 2 censored native warm trials. The medians use completed trials.
