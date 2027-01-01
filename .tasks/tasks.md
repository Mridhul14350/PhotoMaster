# Print Studio task backlog

Work on these tasks one at a time, only when explicitly requested. Research first and write a spec for larger tasks before implementation. Keep tests focused, run them after implementation, and fix any issues they uncover.

| # | Task | Status |
|---|---|---|
| 1 | Offer High and Standard print quality when available from the selected printer. | Complete |
| 2 | Select multiple photos and print them one by one in a single workflow. | Complete |
| 3 | Add per-photo crop and reposition controls. | Complete |
| 4 | Add an option to print multiple photos on one page. | Complete |
| 5 | Add borderless (edge-to-edge) printing with an adjustable image extension beyond the paper edge. | Complete |
| 6 | Add a high-speed or bidirectional printing toggle when supported. | Complete |
| 7 | Allow color or black-and-white printing. | Complete |
| 8 | Add a print preview before sending a job. | Complete |
| 9 | Add print margin controls. | Complete |
| 10 | Support automatic or manual paper orientation (portrait or landscape). | Complete |
| 11 | Crop or trim photos to a selected aspect ratio. | Complete |
| 12 | Allow the number of copies to be set. | Complete |
| 13 | Add a print queue view with pause, resume, and cancel controls. | Complete |

Task 13 review follow-up: uncertain spooler states remain indeterminate and are not offered for retry; completion is reported only when the spooler reports `JOB_STATUS_PRINTED`; N-up processing bounds retained source images. Physical-printer verification remains manual.