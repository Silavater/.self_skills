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

## S02 新的工作階段接手

時機：專案已經有 `.beacon/`，新的工作階段開始，任務是接著做下去。

1. 讀專案規則，再讀 `.beacon/CURRENT.md`。
2. 讀進行中 PART 的 DESIGN、TODO，以及 CURRENT 連到的事故；CURRENT 跟它們對不上的話，先用 `done/` 與事故當證據把它校正，再動手。
3. CURRENT 是 `recovering`？ → S06 第 2 步
4. Waiting On User 有未答的 `[manual-qa]`？ → S09 第 3 步
5. Waiting On User 有未答的 `[approval]`？ → S14 第 5 步
6. CURRENT 是 `blocked`，而且 Waiting On User 還有其他未答項目？ → S08 第 5 步
7. CURRENT 是 `blocked`？ → S16 第 2 步，回來接第 8 步
8. CURRENT 是 `planning-only` 的話，只改 PLAN、DESIGN、TODO，直到有 SLICE 可以開工，再把它升格。
9. 只在 CURRENT 的允許範圍內工作 → S03

完成：這個工作階段知道進行中的 SLICE，而且只在它的範圍內工作。

![S02 流程圖](beacon-scenarios/S02.svg)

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

## S04 完成一個 PART

時機：PART 的 TODO 裡每個 SLICE 都是 `done`、`abandoned` 或 `deferred`。

1. 把 `deferred` 的 SLICE 移到 BACKLOG。
2. 完整 TODO 封存成 `done/` 裡的 `part-XXX-done-todo.md`（開頭寫 `Completed:` 日期），`TODO.md` 留成精簡索引。
3. 在同一個 `done/` 資料夾寫 `verification-report.md`。
4. PLAN 裡把這個 PART 改成 `done`，寫上日期。
5. 已經沒有 `planned` 的 PART？ → 第 9 步
6. PLAN 裡下一個 PART 是哪個不清楚？ → S08，回來接第 7 步
7. 下一個 PART 改成 `designing`、CURRENT 改成 `planning-only`，開始寫它的 DESIGN。
8. → 結束
9. CURRENT 改成 `planning-only`，告訴使用者專案完成了。

完成：PLAN 顯示這個 PART 已 `done`；下一個 PART 進入 `designing`，或已回報專案完成。

![S04 流程圖](beacon-scenarios/S04.svg)

## S05 驗證失敗，修法明顯

時機：UnitTestCore 有檢查失敗，原因和修法都很清楚，而且在 CURRENT 的允許範圍內。

1. 在允許範圍內修好。
2. 重跑 UnitTestCore。
3. 還是失敗？ → S06
4. → S03

完成：驗證通過，不需要開事故。

![S05 流程圖](beacon-scenarios/S05.svg)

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

## S07 工作超出範圍

時機：工作需要動到 CURRENT 允許範圍以外的東西，或出現有風險、不相干的修改。

1. 先停下，不要動手改。
2. 範圍外的檔案已經改了？ → S06
3. 這個修改可以等之後的 SLICE 再做？ → S10
4. 要問使用者的是：範圍能不能放寬，把它納進來 → S08，回來接第 5 步
5. 使用者不同意？ → S10
6. 把這個修改加進 CURRENT 的允許範圍與 TODO 的 SLICE，再動手。

完成：這個修改已記下留待之後；或使用者同意了，CURRENT 的允許範圍與 TODO 都寫上了。

![S07 流程圖](beacon-scenarios/S07.svg)

## S08 需要使用者做決定

時機：沒有使用者的選擇就無法安全繼續：有好幾種合理的解讀、要做停損決定，或要改方向。

1. 決定是因為進行中 SLICE 的檢查失敗、偏離範圍、假設錯誤或停損而起，又還沒有事故的話，照 S06 第 2 步開一個。
2. 把問題寫進 Waiting On User，標成 `[decision]`，附上選項、你的建議，以及回答後要回到哪裡，例如 `(return: S04 step 7)`。
3. 先做範圍內不受這個答案影響的工作。
4. CURRENT 改成 `blocked`，在 Current Blockers 寫明在等這個決定，然後問使用者。
5. 使用者還沒回答？ → 停下
6. 把這一項打勾並補上答案：`- [x] [decision] 問題 → 答案 (YYYY-MM-DD)`。
7. 把結論記到該記的地方：DESIGN、TODO 或封存的證據；範圍變了就更新 CURRENT。
8. 從 Current Blockers 拿掉這個決定，CURRENT 改回第 4 步之前的狀態。

完成：答案已記下，CURRENT 回到原本的狀態；回到呼叫你來的那一步，換了工作階段就照等待項目記的返回點。

![S08 流程圖](beacon-scenarios/S08.svg)

## S09 等使用者手動驗收

時機：自動驗證已通過，驗證計畫裡還有沒通過的手動驗收項目。

1. 在 Waiting On User 加上 `[manual-qa] 要看什麼、在哪裡看`。
2. CURRENT 改成 `blocked`，在 Current Blockers 寫明在等這項驗收，然後請使用者看。
3. 使用者還沒看，或說晚點再看？ → 停下
4. 把這一項打勾，補上使用者的回答與日期。
5. 使用者要在這個 SLICE 的目標內做修改？ → 第 8 步
6. 使用者不接受結果？ → 第 9 步
7. 手動驗收記為 `passed`，清空 Current Blockers，CURRENT 改回 `active` → S03
8. 把修改加進 CURRENT 的允許範圍與 TODO 的 SLICE，CURRENT 改回 `active`，動手修改 → S03
9. 手動驗收記為 `failed` → S06

完成：手動驗收記為 `passed`，S03 可以封存這個 SLICE；或使用者不接受，已經開了事故。

![S09 流程圖](beacon-scenarios/S09.svg)

## S10 冒出新想法或小問題

時機：冒出 CURRENT 範圍以外的想法、錯誤或後續工作。

1. 它擋住或弄壞了進行中的 SLICE？ → S06
2. 沒辦法穩定重現？ → S11
3. 在 BACKLOG 新增一項：`Type:`、`Status: triage`、`Raised:`（日期與 SLICE），加上摘要。
4. 繼續做 CURRENT，不去處理它。

完成：它以 `triage` 記在 BACKLOG，CURRENT 的範圍沒變。

![S10 流程圖](beacon-scenarios/S10.svg)

## S11 重現不了的錯誤

時機：問題出現了，但找不到穩定觸發的方法。

1. 在 BACKLOG 新增或更新一項：`Type: bug`、`Status: observing`、`Seen:`、`Escalate when:`。
2. 每次再出現，就把日期與情況加進 `Seen:`。
3. 開始影響進行中的 SLICE？ → S06
4. 還沒達到 `Escalate when:` 的條件？ → 結束
5. 這一項改回 `triage`。
6. 要問使用者的是：修掉、繼續觀察，還是不管它 → S08，回來接第 7 步
7. 使用者要修？ → S12
8. 把回答記在這一項：改回 `observing` 並寫新的 `Escalate when:`，或改成 `dropped`。

完成：這一項繼續觀察、不再處理，或已排進計畫。

![S11 流程圖](beacon-scenarios/S11.svg)

## S12 BACKLOG 項目要正式排入

時機：BACKLOG 裡有一項要變成正式的工作。

1. 優先順序，或要放在計畫的哪裡不清楚？ → S08，回來接第 2 步
2. 需要一個新的 PART？ → 第 6 步
3. 設計會變的話先改 PART 的 DESIGN，再在 TODO 加一個關卡齊全的 SLICE，驗證指令寫進 manifest。
4. 這一項改成 `promoted`，註明排進哪個 SLICE。
5. → 結束
6. 在 PLAN 加一列 `planned` 的 PART，這一項改成 `promoted` 並註明是哪個 PART。

完成：這一項已 `promoted`，工作已在 PLAN 或某個 TODO 裡；要照正常流程升格進 CURRENT 才會開工。

![S12 流程圖](beacon-scenarios/S12.svg)

## S13 SLICE 太大或切錯

時機：一個 SLICE 有好幾個獨立的成果、越做越大、沒辦法單獨驗證，或小到不值得單獨存在。

1. 它就是 CURRENT 裡的那個，而且還沒有事故？ → S06
2. 依拆分或合併規則重新劃分；每個 SLICE 要有一個成果和自己的完成關卡。
3. 改寫 TODO：第一個沿用舊編號，其餘用接下來的編號，寫明原因，manifest 跟著改。
4. 它不是 CURRENT 裡的那個？ → 結束
5. 在事故裡記下新的劃分；編號還要繼續用的，不要在 `done/` 封存。
6. 照 S03 第 9 步把第一個可開工的 SLICE 升格進 CURRENT，連到事故。

完成：TODO 裡的 SLICE 大小合適，CURRENT 是其中一個；那個 SLICE 通過時，由 S03 把事故結案。

![S13 流程圖](beacon-scenarios/S13.svg)

## S14 放棄或回滾

時機：某個 SLICE 要放棄，或某些工作要回滾。

1. 先停下，不要執行有破壞性的指令。
2. 還沒有事故？ → S06
3. 在事故裡寫明會失去什麼、保留什麼，以及回滾的確切步驟。
4. 在 Waiting On User 加上 `[approval]`，CURRENT 改成 `blocked`，然後問使用者。
5. 使用者還沒回答？ → 停下
6. 把這一項打勾並補上回答與日期，清空 Current Blockers，CURRENT 改成 `recovering`。
7. 使用者不同意？ → S06 第 3 步
8. 只核准回滾？ → 第 10 步
9. TODO 裡把 SLICE 改成 `abandoned` 並寫明原因，CURRENT 封存到 `done/`，事故改成 `abandoned`，替代的工作排進 TODO 或 BACKLOG → S03 第 8 步
10. 照核准的內容回滾，記在事故裡 → S06 第 7 步

完成：核准已記下；SLICE 與事故都已 `abandoned`，或回滾完成、SLICE 繼續。

![S14 流程圖](beacon-scenarios/S14.svg)

## S15 純設計的 SLICE

時機：下一步要產出的是設計而不是程式：比較選項、定案設計，或解決待決問題。

1. 像一般 SLICE 一樣升格；它的完成關卡是可以審閱的設計結果。
2. 在 PART 的 DESIGN 寫出選項與你的建議。
3. 要由使用者選？ → S08，回來接第 4 步
4. 把定案的設計與解決的待決問題寫進 DESIGN，再新增或調整後續的 TODO SLICE，連同 manifest 指令。
5. → S03

完成：設計已定案、待決問題已解決，TODO 有了下一批 SLICE；實作仍要另外升格一個 SLICE。

![S15 流程圖](beacon-scenarios/S15.svg)

## S16 卡在外部（等 CI、等別人）

時機：工作在等代理做不到、也催不了的事：CI、審查、發布、權限，或其他人。

1. CURRENT 改成 `blocked`，在 Current Blockers 寫明在等什麼、從什麼時候開始。
2. 使用者能排除阻礙或要等很久，而且還沒問過使用者？ → S08，回來接第 3 步
3. 使用者決定先把這個 SLICE 放一邊？ → 第 7 步
4. 還沒解除？ → 停下
5. 清空 Current Blockers，CURRENT 改回第 1 步之前的狀態。
6. → 結束
7. CURRENT 封存到 `done/`，TODO 裡把 SLICE 改成 `deferred` → S03 第 8 步

完成：CURRENT 回到原本的狀態、工作繼續；或 SLICE 已 `deferred`，由 S03 讓 CURRENT 接下一個。

![S16 流程圖](beacon-scenarios/S16.svg)

## S17 多個代理平行開發

時機：同一個 repo 要同時有一個以上的代理或工作階段在做。

1. 每個代理各用自己的 worktree 或分支，各有自己的 `.beacon/`。
2. 這幾條工作線需要共用一份計畫，或彼此相依？ → S08，回來接第 3 步
3. 每條線各自當成一個 Beacon 專案來跑，程式碼照一般的分支流程合併。

完成：每個代理都只有自己的一個 CURRENT；沒有任何 CURRENT 同時有兩個進行中的 SLICE。

![S17 流程圖](beacon-scenarios/S17.svg)

## S18 舊專案

時機：PLAN 沒有 `Beacon format: 2`，或各檔案的寫法跟範本有出入。

1. 寬容地讀，使用者沒要求就不改寫舊檔案。
2. 新增或修改的檔案用現行範本，但專案遷移前，PLAN 不要加上 `Beacon format: 2`。
3. 專案還有 `verification/UnitTestCore.ps1` 的話，遷移前照 `references/verification.md` 的方式執行它。
4. 使用者不要完整遷移？ → 結束
5. 在兩個 SLICE 之間（CURRENT 是 `planning-only`）執行 `migrate_beacon.py`，它會列出自動變更和要使用者決定的項目，不改任何檔案。
6. 要問使用者的是：要不要套用自動變更、清單上每一項怎麼處理 → S08，回來接第 7 步
7. 使用者不同意？ → 結束
8. 加上 `--apply` 再執行一次；`.beacon/` 沒有乾淨的 git 版本時，它會先備份。
9. 照使用者的決定處理清單上每一項，再執行一次腳本，確認已經沒有自動變更。

完成：工作繼續、新檔案用現行範本；或專案已是格式 2，清單上每一項都已處理。

![S18 流程圖](beacon-scenarios/S18.svg)

## S19 看整體進度

時機：使用者想看整體狀況：目前的 PART 與 SLICE、等他處理的事、開發軌跡、BACKLOG。

1. 執行 `beacon_view.py` 產生進度頁。
2. 請使用者打開 `.beacon/view/index.html`；你自己不要去讀這些頁面。
3. 你自己要看全貌的話，讀 CURRENT、PLAN 和進行中的 TODO。
4. 有格式提醒的話，下次碰到那些檔案時順手修掉；`format-1` 例外，那只能靠遷移（S18）。

完成：進度頁是最新的，使用者知道去哪裡看。

![S19 流程圖](beacon-scenarios/S19.svg)
