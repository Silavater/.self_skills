# Beacon 情境流程

給人看的版本：Beacon 工作中常見的 19 種情境，各有流程圖與步驟說明。

- 代理照英文版 `skills/dev/beacon-dev-workflow/references/scenarios.md` 執行，那一份是權威；這裡的步驟逐條對應它，編號、分支、目標都一樣。
- 圖由 `doc/beacon-scenarios/build.py` 從兩份文字產生，可以用 draw.io 打開 `doc/beacon-scenarios/beacon-scenarios.drawio` 編輯檢視。改了任一份的步驟就重跑 `python doc/beacon-scenarios/build.py`；只檢查不寫檔用 `--check`。
- 讀圖：白色方框是步驟，黃色菱形是判斷，藍色是接到別的情境，橘色是停下等待，綠色是起點與完成；虛線表示「做完那個情境再回來」。

## 情境一覽

| 情境 | 標題 |
| --- | --- |
| S01 | 新專案，還沒有 .beacon/ |
| S02 | 新的工作階段接手 |
| S03 | 完成一個 SLICE |
| S04 | 完成一個 PART |
| S05 | 驗證失敗，修法明顯 |
| S06 | 原因不明的失敗，或設計假設錯了 |
| S07 | 工作超出範圍 |
| S08 | 需要使用者做決定 |
| S09 | 等使用者手動驗收 |
| S10 | 冒出新想法或小問題 |
| S11 | 重現不了的錯誤 |
| S12 | BACKLOG 項目要正式排入 |
| S13 | SLICE 太大或切錯 |
| S14 | 放棄或回滾 |
| S15 | 純設計的 SLICE |
| S16 | 卡在外部（等 CI、等別人） |
| S17 | 多個代理平行開發 |
| S18 | 舊專案 |
| S19 | 看整體進度 |

## S01 新專案，還沒有 .beacon/

時機：專案還沒有 `.beacon/`，而這份工作需要一份長期的計畫。

1. 執行 `init_beacon.py` 建立骨架。
2. 在 PLAN 寫專案目標，把預留的 PART 列填成 `part-001-<slug>`，狀態 `designing`。
3. 看不出產品或設計的意圖？ → S08，回來接第 4 步
4. 照範本寫這個 PART 的 DESIGN。
5. 寫 TODO：每個 SLICE 都過必要關卡，驗證指令寫進 manifest。
6. PART 改成 `active`，把第一個可開工的 SLICE 升格進 CURRENT。

完成：CURRENT 是 `active`，裡面有一個升格的 SLICE。

![S01 流程圖](beacon-scenarios/S01.svg)

## S03 完成一個 SLICE

時機：CURRENT 允許範圍內的工作做完了。

1. 跑 CURRENT 驗證計畫裡的 UnitTestCore。
2. 有檢查失敗，而且修法很明顯？ → S05
3. 有檢查失敗？ → S06
4. 有手動驗收還沒通過？ → S09
5. CURRENT 連著未結事故的話，在事故裡記下通過的結果，改成 `resolved`。
6. 把 CURRENT 封存到 `done/`：開頭寫 `Completed:` 日期，附驗證證據、手動驗收狀態與事故連結。
7. TODO 裡這個 SLICE 改成 `done`，寫上日期與 commit。
8. TODO 的 SLICE 全都是 `done`、`abandoned` 或 `deferred`？ → S04
9. 升格下一個可開工的 SLICE（TODO 設成 `active`，未答的等待項目帶進新 CURRENT）；沒有就把 CURRENT 設成 `planning-only`，先補齊下一個 SLICE 的關卡。

完成：封存檔在 `done/`，TODO 寫著 `done`，CURRENT 是下一個 SLICE 或 `planning-only`。

![S03 流程圖](beacon-scenarios/S03.svg)

## S06 原因不明的失敗，或設計假設錯了

時機：檢查失敗但原因不明、設計假設錯了、使用者不接受結果，或工作變得不安全、無效、不穩定。

1. 停止擴大範圍。
2. 照範本開事故（已經有就讀它），記下證據與最後一次正常的狀態；CURRENT 與 TODO 的 SLICE 改成 `recovering`，CURRENT 連到事故。
3. 選復原方式：往前修、重切、重新設計、等使用者決定、放棄。
4. 要放棄或回滾？ → S14
5. 要重切 SLICE？ → S13
6. 要等使用者決定，或重新設計會改變 PART 的方向？ → S08，回來接第 3 步
7. 往前修（重新設計就先改 DESIGN、TODO、CURRENT），再重跑 UnitTestCore。
8. 還是失敗？ → 第 3 步
9. 在事故裡記下結果，CURRENT 與 TODO 的 SLICE 改回 `active` → S03

完成：CURRENT 回到 `active`；驗證與手動驗收都通過後，由 S03 把事故結案。

![S06 流程圖](beacon-scenarios/S06.svg)
