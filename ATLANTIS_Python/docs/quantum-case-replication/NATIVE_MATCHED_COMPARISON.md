# Original ATLANTIS and native GPU quantum simulation

Original MATLAB and native GPU analysis clocks cover synchronous attractor discovery and fate classification. Cold end-to-end time adds preparation through availability of in-memory results, including GPU calibration and compilation. Application startup measured by the MATLAB process wrapper is recorded separately. Independent verification follows the timed analysis. The verified cold column adds measured replay costs. The MATLAB rows use the median common replay cost plus their separately measured table comparison. MATLAB exports sorted orbit states, so its basin comparison uses state sets. Native cycle IDs retain the verified transition order. TISON still has no equivalent timed run in the audited distribution.

| Case | Starts | Method | Run | Boundary | Trials | Median seconds | IQR seconds |
|---|---:|---|---|---|---:|---:|---:|
| Colorectal control | 4 | Aer packed | cold | analysis | 1 | 51.271 | 51.271–51.271 |
| Colorectal control | 4 | MATLAB | cold | analysis | 3 | 3.217 | 3.175–3.718 |
| Colorectal control | 4 | MATLAB | warm | analysis | 3 | 1.219 | 1.168–1.227 |
| Colorectal control | 4 | adaptive | cold | analysis | 3 | 6.467 | 6.303–6.505 |
| Colorectal control | 4 | adaptive | warm | analysis | 3 | 6.326 | 6.247–6.422 |
| Colorectal control | 16 | MATLAB | cold | analysis | 3 | 7.259 | 7.248–7.326 |
| Colorectal control | 16 | MATLAB | warm | analysis | 3 | 4.788 | 4.668–4.867 |
| Colorectal control | 16 | adaptive | cold | analysis | 3 | 8.487 | 8.358–8.657 |
| Colorectal control | 16 | adaptive | warm | analysis | 3 | 8.804 | 8.683–8.849 |
| Colorectal control | 16 | grouped | cold | analysis | 2 | 7.842 | 7.826–7.858 |
| Colorectal control | 16 | grouped | warm | analysis | 2 | 7.781 | 7.762–7.799 |
| Colorectal control | 16 | grouped-fresh-buffer | cold | analysis | 1 | 9.251 | 9.251–9.251 |
| Colorectal control | 16 | grouped-fresh-buffer | warm | analysis | 1 | 9.716 | 9.716–9.716 |
| Colorectal control | 16 | grouped-gate-sync | cold | analysis | 1 | 28.983 | 28.983–28.983 |
| Colorectal control | 16 | grouped-gate-sync | warm | analysis | 1 | 31.272 | 31.272–31.272 |
| Colorectal control | 16 | grouped-packed | cold | analysis | 1 | 9.432 | 9.432–9.432 |
| Colorectal control | 16 | grouped-packed | warm | analysis | 1 | 9.772 | 9.772–9.772 |
| Colorectal control | 16 | grouped-serial | cold | analysis | 1 | 37.734 | 37.734–37.734 |
| Colorectal control | 16 | grouped-serial | warm | analysis | 1 | 36.352 | 36.352–36.352 |
| Colorectal control | 16 | singleton | cold | analysis | 3 | 13.543 | 13.422–14.404 |
| Colorectal control | 16 | singleton | warm | analysis | 3 | 14.133 | 14.003–15.716 |
| Colorectal control | 64 | MATLAB | cold | analysis | 3 | 19.774 | 19.628–21.908 |
| Colorectal control | 64 | MATLAB | warm | analysis | 3 | 15.825 | 15.575–17.516 |
| Colorectal control | 64 | adaptive | cold | analysis | 3 | 21.786 | 21.382–21.905 |
| Colorectal control | 64 | adaptive | warm | analysis | 3 | 27.664 | 24.756–28.900 |
| Colorectal control | 128 | MATLAB | cold | analysis | 3 | 40.323 | 40.076–42.450 |
| Colorectal control | 128 | MATLAB | warm | analysis | 3 | 36.418 | 34.839–37.322 |
| Colorectal control | 128 | adaptive | cold | analysis | 3 | 22.813 | 22.544–24.440 |
| Colorectal control | 128 | adaptive | warm | analysis | 3 | 22.368 | 22.244–22.975 |
| Colorectal control | 256 | MATLAB | cold | analysis | 2 | 29.379 | 29.196–29.562 |
| Colorectal control | 256 | MATLAB | warm | analysis | 2 | 24.668 | 24.411–24.924 |
| Colorectal control | 256 | adaptive | cold | analysis | 2 | 26.316 | 25.366–27.266 |
| Colorectal control | 256 | adaptive | warm | analysis | 1 | 24.807 | 24.807–24.807 |
| Colorectal control | 512 | MATLAB | cold | analysis | 2 | 76.852 | 65.944–87.761 |
| Colorectal control | 512 | MATLAB | warm | analysis | 2 | 99.941 | 75.700–124.183 |
| Colorectal control | 512 | adaptive | cold | analysis | 2 | 24.988 | 24.877–25.099 |
| Colorectal control | 512 | adaptive | warm | analysis | 2 | 27.633 | 26.519–28.747 |
| Colorectal control | 1,024 | adaptive | cold | analysis | 1 | 48.070 | 48.070–48.070 |
| Colorectal control | 1,024 | adaptive | warm | analysis | 1 | 28.285 | 28.285–28.285 |
| Colorectal control | 1,024 | grouped | cold | analysis | 1 | 37.195 | 37.195–37.195 |
| Colorectal control | 10,000 | adaptive | cold | analysis | 1 | 29.250 | 29.250–29.250 |
| Colorectal control | 10,000 | grouped | cold | analysis | 1 | 75.522 | 75.522–75.522 |
| Colorectal control | 10,000 | singleton | cold | analysis | 1 | 59.266 | 59.266–59.266 |
| HCT-116 control | 4 | Aer packed | cold | analysis | 1 | 45.246 | 45.246–45.246 |
| HCT-116 control | 4 | MATLAB | cold | analysis | 3 | 2.976 | 2.954–3.048 |
| HCT-116 control | 4 | MATLAB | warm | analysis | 3 | 1.049 | 1.045–1.063 |
| HCT-116 control | 4 | adaptive | cold | analysis | 3 | 6.890 | 6.561–7.325 |
| HCT-116 control | 4 | adaptive | warm | analysis | 3 | 7.588 | 7.227–7.592 |
| HCT-116 control | 16 | MATLAB | cold | analysis | 3 | 7.000 | 6.983–7.033 |
| HCT-116 control | 16 | MATLAB | warm | analysis | 3 | 4.365 | 4.332–4.467 |
| HCT-116 control | 16 | adaptive | cold | analysis | 3 | 16.152 | 16.134–17.122 |
| HCT-116 control | 16 | adaptive | warm | analysis | 3 | 16.328 | 16.163–17.248 |
| HCT-116 control | 16 | grouped | cold | analysis | 3 | 14.879 | 14.491–14.959 |
| HCT-116 control | 16 | grouped | warm | analysis | 3 | 14.313 | 14.241–14.634 |
| HCT-116 control | 16 | singleton | cold | analysis | 3 | 21.644 | 20.848–23.075 |
| HCT-116 control | 16 | singleton | warm | analysis | 3 | 24.068 | 23.070–24.233 |
| HCT-116 control | 64 | MATLAB | cold | analysis | 3 | 17.530 | 17.502–18.485 |
| HCT-116 control | 64 | MATLAB | warm | analysis | 3 | 14.655 | 14.294–15.416 |
| HCT-116 control | 64 | adaptive | cold | analysis | 3 | 19.133 | 17.929–23.336 |
| HCT-116 control | 64 | adaptive | warm | analysis | 3 | 18.149 | 17.953–18.438 |
| HCT-116 control | 128 | MATLAB | cold | analysis | 3 | 13.762 | 13.163–26.646 |
| HCT-116 control | 128 | MATLAB | warm | analysis | 3 | 16.661 | 14.781–26.102 |
| HCT-116 control | 128 | adaptive | cold | analysis | 1 | 21.315 | 21.315–21.315 |
| HCT-116 control | 128 | adaptive | warm | analysis | 1 | 21.773 | 21.773–21.773 |
| HCT-116 control | 256 | MATLAB | cold | analysis | 2 | 27.700 | 27.516–27.884 |
| HCT-116 control | 256 | MATLAB | warm | analysis | 2 | 23.405 | 22.866–23.945 |
| HCT-116 control | 256 | adaptive | cold | analysis | 2 | 29.333 | 28.175–30.492 |
| HCT-116 control | 256 | adaptive | warm | analysis | 1 | 23.467 | 23.467–23.467 |
| HCT-116 control | 512 | MATLAB | cold | analysis | 2 | 52.407 | 51.428–53.385 |
| HCT-116 control | 512 | MATLAB | warm | analysis | 2 | 71.840 | 57.567–86.112 |
| HCT-116 control | 512 | adaptive | cold | analysis | 2 | 29.012 | 27.975–30.048 |
| HCT-116 control | 512 | adaptive | warm | analysis | 2 | 27.072 | 26.268–27.877 |
| HCT-116 control | 1,024 | MATLAB | cold | analysis | 1 | 104.887 | 104.887–104.887 |
| HCT-116 control | 1,024 | MATLAB | warm | analysis | 1 | 95.642 | 95.642–95.642 |
| HCT-116 control | 1,024 | adaptive | cold | analysis | 1 | 64.464 | 64.464–64.464 |
| HCT-116 control | 1,024 | adaptive | warm | analysis | 1 | 43.314 | 43.314–43.314 |
| HCT-116 control | 1,024 | grouped | cold | analysis | 1 | 37.460 | 37.460–37.460 |
| HCT-116 control | 10,000 | adaptive | cold | analysis | 1 | 28.631 | 28.631–28.631 |
| HCT-116 control | 10,000 | grouped | cold | analysis | 1 | 76.683 | 76.683–76.683 |
| HCT-116 control | 10,000 | singleton | cold | analysis | 1 | 53.779 | 53.779–53.779 |
| Colorectal control | 4 | Aer packed | cold | end to end cold | 1 | 52.134 | 52.134–52.134 |
| Colorectal control | 4 | MATLAB | cold | end to end cold | 3 | 3.796 | 3.771–4.465 |
| Colorectal control | 4 | adaptive | cold | end to end cold | 3 | 8.848 | 8.573–9.320 |
| Colorectal control | 16 | MATLAB | cold | end to end cold | 3 | 7.814 | 7.803–7.834 |
| Colorectal control | 16 | adaptive | cold | end to end cold | 3 | 10.959 | 10.950–11.072 |
| Colorectal control | 16 | grouped | cold | end to end cold | 2 | 8.912 | 8.898–8.926 |
| Colorectal control | 16 | grouped-fresh-buffer | cold | end to end cold | 1 | 11.017 | 11.017–11.017 |
| Colorectal control | 16 | grouped-gate-sync | cold | end to end cold | 1 | 29.992 | 29.992–29.992 |
| Colorectal control | 16 | grouped-packed | cold | end to end cold | 1 | 10.748 | 10.748–10.748 |
| Colorectal control | 16 | grouped-serial | cold | end to end cold | 1 | 39.325 | 39.325–39.325 |
| Colorectal control | 16 | singleton | cold | end to end cold | 3 | 15.015 | 14.681–15.896 |
| Colorectal control | 64 | MATLAB | cold | end to end cold | 3 | 20.547 | 20.247–22.587 |
| Colorectal control | 64 | adaptive | cold | end to end cold | 3 | 23.909 | 23.637–24.087 |
| Colorectal control | 128 | MATLAB | cold | end to end cold | 3 | 40.891 | 40.603–43.042 |
| Colorectal control | 128 | adaptive | cold | end to end cold | 3 | 24.875 | 24.634–26.637 |
| Colorectal control | 256 | MATLAB | cold | end to end cold | 2 | 29.598 | 29.410–29.785 |
| Colorectal control | 256 | adaptive | cold | end to end cold | 2 | 28.675 | 27.752–29.598 |
| Colorectal control | 512 | MATLAB | cold | end to end cold | 2 | 77.078 | 66.169–87.986 |
| Colorectal control | 512 | adaptive | cold | end to end cold | 2 | 27.714 | 27.636–27.792 |
| Colorectal control | 1,024 | adaptive | cold | end to end cold | 1 | 50.328 | 50.328–50.328 |
| Colorectal control | 1,024 | grouped | cold | end to end cold | 1 | 38.177 | 38.177–38.177 |
| Colorectal control | 10,000 | adaptive | cold | end to end cold | 1 | 31.957 | 31.957–31.957 |
| Colorectal control | 10,000 | grouped | cold | end to end cold | 1 | 76.486 | 76.486–76.486 |
| Colorectal control | 10,000 | singleton | cold | end to end cold | 1 | 60.798 | 60.798–60.798 |
| HCT-116 control | 4 | Aer packed | cold | end to end cold | 1 | 45.915 | 45.915–45.915 |
| HCT-116 control | 4 | MATLAB | cold | end to end cold | 3 | 3.711 | 3.621–3.786 |
| HCT-116 control | 4 | adaptive | cold | end to end cold | 3 | 9.186 | 8.906–9.666 |
| HCT-116 control | 16 | MATLAB | cold | end to end cold | 3 | 7.728 | 7.719–7.776 |
| HCT-116 control | 16 | adaptive | cold | end to end cold | 3 | 18.379 | 18.281–19.303 |
| HCT-116 control | 16 | grouped | cold | end to end cold | 3 | 16.113 | 15.743–16.131 |
| HCT-116 control | 16 | singleton | cold | end to end cold | 3 | 22.748 | 22.063–24.120 |
| HCT-116 control | 64 | MATLAB | cold | end to end cold | 3 | 18.153 | 18.145–19.157 |
| HCT-116 control | 64 | adaptive | cold | end to end cold | 3 | 21.448 | 20.376–25.725 |
| HCT-116 control | 128 | MATLAB | cold | end to end cold | 3 | 14.260 | 13.530–27.233 |
| HCT-116 control | 128 | adaptive | cold | end to end cold | 1 | 23.927 | 23.927–23.927 |
| HCT-116 control | 256 | MATLAB | cold | end to end cold | 2 | 27.953 | 27.766–28.140 |
| HCT-116 control | 256 | adaptive | cold | end to end cold | 2 | 31.621 | 30.411–32.832 |
| HCT-116 control | 512 | MATLAB | cold | end to end cold | 2 | 52.700 | 51.752–53.648 |
| HCT-116 control | 512 | adaptive | cold | end to end cold | 2 | 31.252 | 30.231–32.274 |
| HCT-116 control | 1,024 | MATLAB | cold | end to end cold | 1 | 105.155 | 105.155–105.155 |
| HCT-116 control | 1,024 | adaptive | cold | end to end cold | 1 | 66.275 | 66.275–66.275 |
| HCT-116 control | 1,024 | grouped | cold | end to end cold | 1 | 38.633 | 38.633–38.633 |
| HCT-116 control | 10,000 | adaptive | cold | end to end cold | 1 | 31.418 | 31.418–31.418 |
| HCT-116 control | 10,000 | grouped | cold | end to end cold | 1 | 77.652 | 77.652–77.652 |
| HCT-116 control | 10,000 | singleton | cold | end to end cold | 1 | 54.802 | 54.802–54.802 |
| Colorectal control | 4 | MATLAB | warm | end to end warm | 3 | 1.352 | 1.270–1.364 |
| Colorectal control | 4 | adaptive | warm | end to end warm | 3 | 6.326 | 6.247–6.422 |
| Colorectal control | 16 | MATLAB | warm | end to end warm | 3 | 4.921 | 4.803–5.008 |
| Colorectal control | 16 | adaptive | warm | end to end warm | 3 | 8.804 | 8.683–8.849 |
| Colorectal control | 16 | grouped | warm | end to end warm | 2 | 7.781 | 7.762–7.799 |
| Colorectal control | 16 | grouped-fresh-buffer | warm | end to end warm | 1 | 9.716 | 9.716–9.716 |
| Colorectal control | 16 | grouped-gate-sync | warm | end to end warm | 1 | 31.272 | 31.272–31.272 |
| Colorectal control | 16 | grouped-packed | warm | end to end warm | 1 | 9.772 | 9.772–9.772 |
| Colorectal control | 16 | grouped-serial | warm | end to end warm | 1 | 36.352 | 36.352–36.352 |
| Colorectal control | 16 | singleton | warm | end to end warm | 3 | 14.133 | 14.003–15.716 |
| Colorectal control | 64 | MATLAB | warm | end to end warm | 3 | 15.948 | 15.689–17.643 |
| Colorectal control | 64 | adaptive | warm | end to end warm | 3 | 27.664 | 24.756–28.900 |
| Colorectal control | 128 | MATLAB | warm | end to end warm | 3 | 36.541 | 34.951–37.437 |
| Colorectal control | 128 | adaptive | warm | end to end warm | 3 | 22.368 | 22.244–22.975 |
| Colorectal control | 256 | MATLAB | warm | end to end warm | 2 | 24.718 | 24.459–24.976 |
| Colorectal control | 256 | adaptive | warm | end to end warm | 1 | 24.807 | 24.807–24.807 |
| Colorectal control | 512 | MATLAB | warm | end to end warm | 2 | 100.071 | 75.827–124.315 |
| Colorectal control | 512 | adaptive | warm | end to end warm | 2 | 27.633 | 26.519–28.747 |
| Colorectal control | 1,024 | adaptive | warm | end to end warm | 1 | 28.285 | 28.285–28.285 |
| HCT-116 control | 4 | MATLAB | warm | end to end warm | 3 | 1.305 | 1.264–1.310 |
| HCT-116 control | 4 | adaptive | warm | end to end warm | 3 | 7.588 | 7.227–7.592 |
| HCT-116 control | 16 | MATLAB | warm | end to end warm | 3 | 4.608 | 4.603–4.706 |
| HCT-116 control | 16 | adaptive | warm | end to end warm | 3 | 16.328 | 16.163–17.248 |
| HCT-116 control | 16 | grouped | warm | end to end warm | 3 | 14.313 | 14.241–14.634 |
| HCT-116 control | 16 | singleton | warm | end to end warm | 3 | 24.068 | 23.070–24.233 |
| HCT-116 control | 64 | MATLAB | warm | end to end warm | 3 | 14.843 | 14.498–15.642 |
| HCT-116 control | 64 | adaptive | warm | end to end warm | 3 | 18.149 | 17.953–18.438 |
| HCT-116 control | 128 | MATLAB | warm | end to end warm | 3 | 16.742 | 14.881–26.278 |
| HCT-116 control | 128 | adaptive | warm | end to end warm | 1 | 21.773 | 21.773–21.773 |
| HCT-116 control | 256 | MATLAB | warm | end to end warm | 2 | 23.501 | 22.953–24.048 |
| HCT-116 control | 256 | adaptive | warm | end to end warm | 1 | 23.467 | 23.467–23.467 |
| HCT-116 control | 512 | MATLAB | warm | end to end warm | 2 | 72.084 | 57.827–86.342 |
| HCT-116 control | 512 | adaptive | warm | end to end warm | 2 | 27.072 | 26.268–27.877 |
| HCT-116 control | 1,024 | MATLAB | warm | end to end warm | 1 | 95.893 | 95.893–95.893 |
| HCT-116 control | 1,024 | adaptive | warm | end to end warm | 1 | 43.314 | 43.314–43.314 |
| Colorectal control | 4 | Aer packed | cold | verified cold | 1 | 52.432 | 52.432–52.432 |
| Colorectal control | 4 | MATLAB | cold | verified cold | 3 | 4.104 | 4.080–4.774 |
| Colorectal control | 4 | adaptive | cold | verified cold | 3 | 9.136 | 8.871–9.608 |
| Colorectal control | 16 | MATLAB | cold | verified cold | 3 | 8.224 | 8.211–8.246 |
| Colorectal control | 16 | adaptive | cold | verified cold | 3 | 11.391 | 11.355–11.488 |
| Colorectal control | 16 | grouped | cold | verified cold | 2 | 9.297 | 9.282–9.313 |
| Colorectal control | 16 | grouped-fresh-buffer | cold | verified cold | 1 | 11.409 | 11.409–11.409 |
| Colorectal control | 16 | grouped-gate-sync | cold | verified cold | 1 | 30.370 | 30.370–30.370 |
| Colorectal control | 16 | grouped-packed | cold | verified cold | 1 | 11.205 | 11.205–11.205 |
| Colorectal control | 16 | grouped-serial | cold | verified cold | 1 | 39.716 | 39.716–39.716 |
| Colorectal control | 16 | singleton | cold | verified cold | 3 | 15.410 | 15.076–16.289 |
| Colorectal control | 64 | MATLAB | cold | verified cold | 3 | 21.631 | 21.329–23.672 |
| Colorectal control | 64 | adaptive | cold | verified cold | 3 | 24.946 | 24.651–25.086 |
| Colorectal control | 128 | MATLAB | cold | verified cold | 3 | 42.090 | 41.799–44.241 |
| Colorectal control | 128 | adaptive | cold | verified cold | 3 | 25.907 | 25.700–27.675 |
| Colorectal control | 256 | MATLAB | cold | verified cold | 2 | 30.949 | 30.759–31.139 |
| Colorectal control | 256 | adaptive | cold | verified cold | 2 | 29.832 | 28.918–30.746 |
| Colorectal control | 512 | MATLAB | cold | verified cold | 2 | 78.809 | 67.897–89.720 |
| Colorectal control | 512 | adaptive | cold | verified cold | 2 | 29.086 | 29.027–29.145 |
| Colorectal control | 1,024 | adaptive | cold | verified cold | 1 | 51.855 | 51.855–51.855 |
| Colorectal control | 1,024 | grouped | cold | verified cold | 1 | 39.621 | 39.621–39.621 |
| Colorectal control | 10,000 | adaptive | cold | verified cold | 1 | 41.717 | 41.717–41.717 |
| Colorectal control | 10,000 | grouped | cold | verified cold | 1 | 87.978 | 87.978–87.978 |
| Colorectal control | 10,000 | singleton | cold | verified cold | 1 | 73.481 | 73.481–73.481 |
| HCT-116 control | 4 | Aer packed | cold | verified cold | 1 | 46.204 | 46.204–46.204 |
| HCT-116 control | 4 | MATLAB | cold | verified cold | 3 | 4.008 | 3.917–4.083 |
| HCT-116 control | 4 | adaptive | cold | verified cold | 3 | 9.481 | 9.195–9.959 |
| HCT-116 control | 16 | MATLAB | cold | verified cold | 3 | 8.481 | 8.477–8.535 |
| HCT-116 control | 16 | adaptive | cold | verified cold | 3 | 19.124 | 19.021–20.054 |
| HCT-116 control | 16 | grouped | cold | verified cold | 3 | 16.824 | 16.460–16.855 |
| HCT-116 control | 16 | singleton | cold | verified cold | 3 | 23.488 | 22.814–24.871 |
| HCT-116 control | 64 | MATLAB | cold | verified cold | 3 | 19.000 | 18.993–19.998 |
| HCT-116 control | 64 | adaptive | cold | verified cold | 3 | 22.224 | 21.136–26.504 |
| HCT-116 control | 128 | MATLAB | cold | verified cold | 3 | 15.433 | 14.704–28.410 |
| HCT-116 control | 128 | adaptive | cold | verified cold | 1 | 24.950 | 24.950–24.950 |
| HCT-116 control | 256 | MATLAB | cold | verified cold | 2 | 29.324 | 29.141–29.506 |
| HCT-116 control | 256 | adaptive | cold | verified cold | 2 | 32.726 | 31.519–33.934 |
| HCT-116 control | 512 | MATLAB | cold | verified cold | 2 | 54.410 | 53.478–55.341 |
| HCT-116 control | 512 | adaptive | cold | verified cold | 2 | 32.500 | 31.503–33.498 |
| HCT-116 control | 1,024 | MATLAB | cold | verified cold | 1 | 107.272 | 107.272–107.272 |
| HCT-116 control | 1,024 | adaptive | cold | verified cold | 1 | 67.674 | 67.674–67.674 |
| HCT-116 control | 1,024 | grouped | cold | verified cold | 1 | 40.045 | 40.045–40.045 |
| HCT-116 control | 10,000 | adaptive | cold | verified cold | 1 | 39.279 | 39.279–39.279 |
| HCT-116 control | 10,000 | grouped | cold | verified cold | 1 | 85.077 | 85.077–85.077 |
| HCT-116 control | 10,000 | singleton | cold | verified cold | 1 | 62.771 | 62.771–62.771 |

A single observation has no measured run-to-run variability. Censored attempts remain in `measurements.csv` and are omitted from completion medians.

## Same-boundary timing ratios

Ratios use the matched analysis protocol and independent agreement. Values divide the original MATLAB median by the native adaptive median. Values below one favor MATLAB.

| Case | Starts | Boundary | Run | MATLAB trials | GPU trials | MATLAB / GPU |
|---|---:|---|---|---:|---:|---:|
| Colorectal control | 4 | analysis | cold | 3 | 3 | 0.50× |
| Colorectal control | 4 | end to end cold | cold | 3 | 3 | 0.43× |
| Colorectal control | 4 | analysis | warm | 3 | 3 | 0.19× |
| Colorectal control | 16 | analysis | cold | 3 | 3 | 0.86× |
| Colorectal control | 16 | end to end cold | cold | 3 | 3 | 0.71× |
| Colorectal control | 16 | analysis | warm | 3 | 3 | 0.54× |
| Colorectal control | 64 | analysis | cold | 3 | 3 | 0.91× |
| Colorectal control | 64 | end to end cold | cold | 3 | 3 | 0.86× |
| Colorectal control | 64 | analysis | warm | 3 | 3 | 0.57× |
| Colorectal control | 128 | analysis | cold | 3 | 3 | 1.77× |
| Colorectal control | 128 | end to end cold | cold | 3 | 3 | 1.64× |
| Colorectal control | 128 | analysis | warm | 3 | 3 | 1.63× |
| Colorectal control | 256 | analysis | cold | 2 | 2 | 1.12× |
| Colorectal control | 256 | end to end cold | cold | 2 | 2 | 1.03× |
| Colorectal control | 256 | analysis | warm | 2 | 1 | 0.99× |
| Colorectal control | 512 | analysis | cold | 2 | 2 | 3.08× |
| Colorectal control | 512 | end to end cold | cold | 2 | 2 | 2.78× |
| Colorectal control | 512 | analysis | warm | 2 | 2 | 3.62× |
| HCT-116 control | 4 | analysis | cold | 3 | 3 | 0.43× |
| HCT-116 control | 4 | end to end cold | cold | 3 | 3 | 0.40× |
| HCT-116 control | 4 | analysis | warm | 3 | 3 | 0.14× |
| HCT-116 control | 16 | analysis | cold | 3 | 3 | 0.43× |
| HCT-116 control | 16 | end to end cold | cold | 3 | 3 | 0.42× |
| HCT-116 control | 16 | analysis | warm | 3 | 3 | 0.27× |
| HCT-116 control | 64 | analysis | cold | 3 | 3 | 0.92× |
| HCT-116 control | 64 | end to end cold | cold | 3 | 3 | 0.85× |
| HCT-116 control | 64 | analysis | warm | 3 | 3 | 0.81× |
| HCT-116 control | 128 | analysis | cold | 3 | 1 | 0.65× |
| HCT-116 control | 128 | end to end cold | cold | 3 | 1 | 0.60× |
| HCT-116 control | 128 | analysis | warm | 3 | 1 | 0.77× |
| HCT-116 control | 256 | analysis | cold | 2 | 2 | 0.94× |
| HCT-116 control | 256 | end to end cold | cold | 2 | 2 | 0.88× |
| HCT-116 control | 512 | analysis | cold | 2 | 2 | 1.81× |
| HCT-116 control | 512 | end to end cold | cold | 2 | 2 | 1.69× |
| HCT-116 control | 512 | analysis | warm | 2 | 2 | 2.65× |
| HCT-116 control | 1,024 | analysis | cold | 1 | 1 | 1.63× |
| HCT-116 control | 1,024 | end to end cold | cold | 1 | 1 | 1.59× |
| HCT-116 control | 1,024 | analysis | warm | 1 | 1 | 2.21× |

- Colorectal control cold analysis first favored native GPU at 128 starts.
- Colorectal control warm analysis first favored native GPU at 128 starts. MATLAB was faster again at 256 starts.
- HCT-116 control cold analysis first favored native GPU at 512 starts.
- HCT-116 control warm analysis first favored native GPU at 512 starts.

These are crossovers on a tested grid of cohort prefixes. The measurements do not imply a monotonic or general break-even size.

## Original 10,000-start cohorts

- Colorectal – 15 of 15 original cohorts completed with independent agreement. 15 cohorts have a returned trajectory record.
- HCT-116 – 51 of 51 original cohorts completed with independent agreement. 51 cohorts have a returned trajectory record.

## Runtime and structure within the 201-variable studies

Rank correlations describe completed cohorts at a fixed node count and cohort size. Shared models and repeated conditions limit generalization.

| Case | Completed cohorts | Factor | Spearman correlation with analysis time |
|---|---:|---|---:|
| Colorectal | 15 | first tick instances | 0.007 |
| Colorectal | 15 | gates | -0.633 |
| Colorectal | 15 | transition rows | 0.743 |
| Colorectal | 15 | gate calls | -0.521 |
| HCT-116 | 51 | first tick instances | 0.119 |
| HCT-116 | 51 | peak width | 0.079 |
| HCT-116 | 51 | gates | 0.202 |
| HCT-116 | 51 | transition rows | 0.692 |
| HCT-116 | 51 | gate calls | 0.618 |

## Full-control circuit ablation

| Control | Policy | First-update instances | Peak wires | Template gates | Analysis seconds |
|---|---|---:|---:|---:|---:|
| Colorectal control | adaptive | 19,632 | 13 | 4,961 | 29.25 (complete) |
| Colorectal control | grouped | 89,148 | 16 | 4,963 | 75.52 (complete) |
| Colorectal control | singleton | 17,674 | 13 | 4,961 | 59.27 (complete) |
| HCT-116 control | adaptive | 19,248 | 13 | 4,892 | 28.63 (complete) |
| HCT-116 control | grouped | 86,154 | 16 | 4,892 | 76.68 (complete) |
| HCT-116 control | singleton | 17,540 | 13 | 4,892 | 53.78 (complete) |

## Controlled native component ablations

The grouped plan and 16-start colorectal cohort were held fixed. Each variant changes one executor setting.

| Variant | Run | Trials | Median seconds | IQR seconds |
|---|---|---:|---:|---:|
| grouped | cold | 2 | 7.842 | 7.826–7.858 |
| grouped | warm | 2 | 7.781 | 7.762–7.799 |
| grouped-fresh-buffer | cold | 1 | 9.251 | 9.251–9.251 |
| grouped-fresh-buffer | warm | 1 | 9.716 | 9.716–9.716 |
| grouped-gate-sync | cold | 1 | 28.983 | 28.983–28.983 |
| grouped-gate-sync | warm | 1 | 31.272 | 31.272–31.272 |
| grouped-packed | cold | 1 | 9.432 | 9.432–9.432 |
| grouped-packed | warm | 1 | 9.772 | 9.772–9.772 |
| grouped-serial | cold | 1 | 37.734 | 37.734–37.734 |
| grouped-serial | warm | 1 | 36.352 | 36.352–36.352 |
