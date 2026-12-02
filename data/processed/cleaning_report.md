# Taiwan MOENV AQI Historical Dataset (AQX_P_488) Cleaning Report

## 1. Executive Summary
- **Audit Period**: 2026-01-01 to 2026-10-29
- **Raw CSV Files Audited**: 10
- **Total Raw Input Rows**: 979,537
- **Valid Clean Observations**: 610,762
- **Isolated Conflict Groups**: 8
- **Total Conflicting / Unresolved Rows**: 16
- **Recovered SiteId Count**: 4

## 2. File-level Integrity & MD5 Checksums

| File Name | File Size (Bytes) | Row Count | MD5 Checksum |
| :--- | :--- | :--- | :--- |
| `空氣品質指標(AQI)(歷史資料) (2026-01).csv` | 9,093,243 | 64,686 | `ffada355fe2ec79969779d20f4900e6a` |
| `空氣品質指標(AQI)(歷史資料) (2026-02).csv` | 8,057,756 | 57,035 | `c644d12df5118449d0dc7f441dcf465f` |
| `空氣品質指標(AQI)(歷史資料) (2026-03).csv` | 17,342,783 | 125,256 | `cd56a13b2c5d2088e6a560628eaca58e` |
| `空氣品質指標(AQI)(歷史資料) (2026-04).csv` | 16,713,941 | 120,288 | `8cc13a23d22ff71669d2e4334732d454` |
| `空氣品質指標(AQI)(歷史資料) (2026-05).csv` | 16,781,845 | 124,656 | `512cc5fbd393e40b249f78d425362866` |
| `空氣品質指標(AQI)(歷史資料) (2026-06).csv` | 15,674,940 | 120,035 | `00fc61b370b93ccb8651b3e2560f1eb4` |
| `空氣品質指標(AQI)(歷史資料) (2026-07).csv` | 7,987,124 | 62,325 | `241d29017b5c54b8696b6d8d3e60175b` |
| `空氣品質指標(AQI)(歷史資料) (2026-08).csv` | 10,042,766 | 77,868 | `b449c8732de4a56a7adbaeaa0807aca3` |
| `空氣品質指標(AQI)(歷史資料) (2026-09).csv` | 13,780,505 | 102,648 | `4fb5d8239162d885c2d5e8d58c18fc46` |
| `空氣品質指標(AQI)(歷史資料) (2026-10).csv` | 17,047,773 | 124,740 | `69d32f8850b8788b30866665d13ac9b8` |

## 3. Data Cleaning & Integrity Policies Applied
- **Sentinel Normalization**: `-`, `--`, `NA`, and blank strings converted to NULL/None.
- **Primary Key Deduplication**: Grouped on `(SiteId, DataCreationDate)`. Identical observations safely merged.
- **Conflict Isolation**: All variants with conflicting measurements excluded from clean dataset and logged.
- **Spatial SiteId Recovery**: Missing `SiteId` filled ONLY when county and coordinates uniquely matched a known station.

---
*Report generated automatically by Taiwan Air Quality Evidence Agent pipeline.*