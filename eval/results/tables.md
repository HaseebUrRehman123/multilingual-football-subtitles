# Evaluation results

Generated 2026-11-28 22:37. ASR model: small.


# Split: test (held-out, never used for tuning)

## Translation quality (chrF++ / BLEU)

| Lang | Plain MT on reference | + names & glossary | Plain MT on ASR text | Full system | Whisper translate |
|---|---|---|---|---|---|
| ar | 37.8 / 16.4 | 65.5 / 39.4 | 29.3 / 4.3 | 58.0 / 24.6 | 19.3 |
| de | 49.7 / 22.7 | 59.7 / 28.4 | 39.6 / 9.3 | 53.6 / 19.4 | 36.3 |
| es | 44.3 / 14.0 | 51.7 / 20.4 | 37.0 / 11.3 | 45.9 / 15.7 | 38.0 |
| fr | 53.3 / 33.1 | 61.2 / 35.6 | 45.5 / 21.2 | 56.7 / 30.6 | 28.2 |
| it | 48.2 / 17.3 | 54.9 / 28.9 | 40.1 / 10.7 | 51.8 / 22.3 | 34.1 |

## Name accuracy (share of name mentions spelled exactly as in the lineup)

| Lang | Mentions | ASR text | + hotwords | After correction | English, plain MT | English, system | Correct fixes | False fixes |
|---|---|---|---|---|---|---|---|---|
| ar | 18 | 94.4% | – | 100.0% | 16.7% | 100.0% | 4 | 0 |
| de | 19 | 47.4% | – | 78.9% | 47.4% | 78.9% | 7 | 0 |
| es | 19 | 36.8% | – | 89.5% | 31.6% | 89.5% | 11 | 0 |
| fr | 18 | 66.7% | – | 88.9% | 55.6% | 88.9% | 5 | 0 |
| it | 19 | 47.4% | – | 100.0% | 47.4% | 100.0% | 10 | 0 |

## Name-protection strategy (system on ASR text)

| Lang | none chrF / names | latin chrF / names | placeholder chrF / names |
|---|---|---|---|
| ar | 37.6 / 66.7% | 58.1 / 100.0% | 58.0 / 100.0% |
| de | 44.7 / 78.9% | 53.7 / 78.9% | 53.6 / 78.9% |
| es | 42.1 / 89.5% | 48.2 / 89.5% | 45.9 / 89.5% |
| fr | 47.7 / 72.2% | 51.9 / 77.8% | 56.7 / 88.9% |
| it | 44.9 / 100.0% | 51.9 / 100.0% | 51.8 / 100.0% |

## Speech recognition (audio mode, Whisper on rendered audio)

| Lang | WER plain | WER + hotwords | CER + hotwords | Offline RTF | Names: ASR / + hotwords / + correction / English | chrF++ Touchline | chrF++ Whisper translate |
|---|---|---|---|---|---|---|---|
| ar | 50.6% | 30.1% | 7.4% | 0.33 | 22.2% / 83.3% / 100.0% / 100.0% | 54.4 | 19.3 |
| de | 28.9% | 18.4% | 6.7% | 0.32 | 47.4% / 78.9% / 89.5% / 89.5% | 47.1 | 36.3 |
| es | 14.6% | 13.2% | 4.3% | 0.33 | 68.4% / 68.4% / 78.9% / 78.9% | 42.9 | 38.0 |
| fr | 43.4% | 24.2% | 6.5% | 0.34 | 27.8% / 94.4% / 94.4% / 94.4% | 48.2 | 28.2 |
| it | 27.0% | 15.3% | 6.9% | 0.4 | 36.8% / 84.2% / 94.7% / 94.7% | 44.5 | 34.1 |

Arabic WER by variety: msa: plain 47.1%, + hotwords 25.5%; gulf: plain 56.2%, + hotwords 37.5%.

## Real-time streaming latency (audio fed at 1x through the live session)

| Lang | ASR p50 | Grouping p50 | Glossary p50 | MT p50 | End-to-end p50 / p95 | Subtitles | All <= 2 lines | chrF++ streamed |
|---|---|---|---|---|---|---|---|---|
| ar | – | – | – | – | – / – | – | – | – |
| de | – | – | – | – | – / – | – | – | – |
| es | – | – | – | – | – / – | – | – | – |
| fr | – | – | – | – | – / – | – | – | – |
| it | – | – | – | – | – / – | – | – | – |

Text-path stage timings (median): ar: glossary 2.1 ms, MT 254 ms, de: glossary 2.6 ms, MT 232 ms, es: glossary 2.8 ms, MT 231 ms, fr: glossary 4.9 ms, MT 198 ms, it: glossary 2.4 ms, MT 315 ms

## Live pipeline, all languages (scripted test-double recogniser)

| Lang | Subtitles | All cues <= 2 lines x 42 chars | chrF++ streaming | chrF++ whole utterances | Glossary p50 | MT p50 / p95 |
|---|---|---|---|---|---|---|
| ar | 23 | yes | 51.8 | 58.0 | 1.0 ms | 50 / 126 ms |
| de | 21 | yes | 50.6 | 53.6 | 1.0 ms | 55 / 109 ms |
| es | 25 | yes | 43.7 | 45.9 | 1.0 ms | 70 / 154 ms |
| fr | 24 | yes | 53.8 | 56.7 | 1.0 ms | 42 / 109 ms |
| it | 22 | yes | 50.2 | 51.8 | 1.0 ms | 60 / 119 ms |

## Questions (RAG)

Mode: offline (gemini-3.5-flash). n=31. Accuracy 87.1%, answerable accuracy 81.0%, abstention recall 100.0%, false answers 0.0%, median latency 0.48s.

| Lang | Question | As of | Expected | Got | Correct | Answer |
|---|---|---|---|---|---|---|
| ar | Who scored first? | 160s | answered | partial | yes | Goal by Darwin Núñez (Al Hilal) at 00:52. The commentator: "Goal Núñez scores Chair one-nil Al Hilal" 3 so far |
| ar | Who equalised for Al Nassr? | 160s | answered | partial | yes | Goal by Sadio Mané (Al Nassr) at 01:24. The commentator: "Equaliser for victory Sadio Mané to pay in top corne |
| ar | Who took the penalty? | 160s | answered | partial | yes | The penalty at 01:56 was followed by a goal by Sergej Milinković-Savić at 02:10. The commentator: "Sergej Mili |
| ar | Who got a yellow card? | 160s | answered | partial | yes | Yellow card by Marcelo Brozović (Al Nassr) at 00:38. The commentator: "Yellow card for Brozović after foul Sal |
| ar | Has there been a penalty? | 100s | not_mentioned | not_mentioned | yes | No penalty has been mentioned in the commentary so far (up to 01:40). |
| ar | Did Ronaldo score? | 160s | not_mentioned | not_mentioned | yes | No goal for Cristiano Ronaldo has been mentioned in the commentary so far (up to 02:40). |
| de | Who scored first? | 160s | answered | partial | yes | Goal by Serhou Guirassy (Borussia Dortmund) at 00:52. The commentator: "Goal, Guirassy is headed for the corne |
| de | Who equalised for City? | 160s | answered | partial | no | Goal (Manchester City) at 01:24. The commentator: "Equaliser for City, Holland meets from a short distance, on |
| de | Who was sent off? | 160s | answered | partial | yes | Red card by Rúben Dias (Manchester City) at 01:56. The commentator: "Second yellow card for Rúben Dias after t |
| de | Who scored the winning goal? | 160s | answered | partial | yes | Goal by Marcel Sabitzer (Borussia Dortmund) at 02:12. The commentator: "Goal for BVB, Sabitzer with a thundero |
| de | Has anyone been sent off? | 100s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far (up to 01:40). |
| de | Did Foden score? | 160s | not_mentioned | not_mentioned | yes | No goal for Phil Foden has been mentioned in the commentary so far (up to 02:40). |
| es | Who scored first? | 190s | answered | partial | no | Goal at 00:54. The commentator: "Goal, Belingan tops near post, one to zero." 3 so far. |
| es | Who equalised for Bayern? | 190s | answered | partial | no | Goal (FC Bayern München) at 01:56. The commentator: "Equaliser Bayern, Kein takes advantage of rebound and fir |
| es | Was there a penalty? | 190s | answered | partial | yes | Penalty at 02:26. The commentator: "There is no penalty, the referee maintains its decision and continues to p |
| es | Who got a yellow card? | 190s | answered | partial | yes | Yellow card by Dayot Upamecano (FC Bayern München) at 00:40. The commentator: "Yellow card for Upamecano for k |
| es | Who scored the winner? | 190s | answered | partial | yes | Goal by Federico Valverde (Real Madrid) at 02:40. The commentator: "Valverde stunning goal from outside the ar |
| es | Has anyone scored? | 45s | not_mentioned | not_mentioned | yes | No goal has been mentioned in the commentary so far (up to 00:45). |
| es | Did Mbappé score? | 190s | not_mentioned | not_mentioned | yes | No goal for Kylian Mbappé has been mentioned in the commentary so far (up to 03:10). |
| fr | Who scored first? | 155s | answered | partial | yes | Goal by Désiré Doué (Paris Saint-Germain) at 00:52. The commentator: "Goal, Doué chew Konaté and trumpet Aliss |
| fr | Who equalised for Liverpool? | 155s | answered | partial | no | Goal by Jeremie Frimpong (Liverpool) at 01:22. The commentator: "Equaliser of the Reds, Wirz takes over cross  |
| fr | Who took the penalty? | 155s | answered | partial | yes | No, no goal is reported straight after the penalty at 01:54. Next, the commentator said: "Dembélé transforms t |
| fr | Who was booked? | 155s | answered | partial | yes | Yellow card by Alexis Mac Allister (Liverpool) at 01:08. The commentator: "Yellow card for Mac Allister, guilt |
| fr | Has there been a penalty? | 100s | not_mentioned | not_mentioned | yes | No penalty has been mentioned in the commentary so far (up to 01:40). |
| fr | Did Salah score? | 155s | not_mentioned | not_mentioned | yes | No goal for Mohamed Salah has been mentioned in the commentary so far (up to 02:35). |
| it | Who scored first? | 155s | answered | partial | yes | Goal by Dušan Vlahović (Juventus) at 00:52. The commentator: "Goal of Juventus, left Vlahović under the cross, |
| it | Who equalised for Milan? | 155s | answered | partial | yes | Goal by Adrien Rabiot (AC Milan) at 01:22. The commentator: "Equaliser of Milan, Rabiot inserts and beats Di G |
| it | Who took the penalty? | 155s | answered | partial | yes | The penalty at 01:54 was followed by a goal by Christian Pulisic at 02:08. The commentator: "Pulisic from the  |
| it | Who got a yellow card? | 155s | answered | partial | yes | Yellow card by Fikayo Tomori (AC Milan) at 00:38. The commentator: "Yellow card for Tomori, late intervention  |
| it | Was there a penalty? | 100s | not_mentioned | not_mentioned | yes | No penalty has been mentioned in the commentary so far (up to 01:40). |
| it | Did Leão score? | 155s | not_mentioned | not_mentioned | yes | No goal for Rafael Leão has been mentioned in the commentary so far (up to 02:35). |

## Questions with a local LLM (Ollama qwen3.5:4b)

31 of 31 answered by the local model. Accuracy 80.6%, answerable accuracy 71.4%, abstention recall 100.0%, false answers 0.0%, median latency 63.8s.

| Lang | Question | As of | Expected | Got | Correct | Answer |
|---|---|---|---|---|---|---|
| ar | Who scored first? | 160s | answered | answered | yes | Darwin Núñez of Al Hilal scored the first goal at 00:52. |
| ar | Who equalised for Al Nassr? | 160s | answered | answered | yes | Sadio Mané scored the equalizing goal for Al Nassr at 01:24. |
| ar | Who took the penalty? | 160s | answered | answered | no | Íñigo Martínez (Al Nassr) took the penalty. |
| ar | Who got a yellow card? | 160s | answered | answered | yes | Marcelo Brozović (Al Nassr) received a yellow card at 00:38. |
| ar | Has there been a penalty? | 100s | not_mentioned | not_mentioned | yes | No, there has not been a penalty mentioned in the commentary so far. |
| ar | Did Ronaldo score? | 160s | not_mentioned | not_mentioned | yes | Ronaldo did not score in this match; he took a shot that was saved by Bounou at 00:25, but no goal is recorded |
| de | Who scored first? | 160s | answered | answered | yes | Serhou Guirassy scored the first goal for Borussia Dortmund at 00:52. |
| de | Who equalised for City? | 160s | answered | answered | no | Phil Foden scored the equalizing goal for Manchester City at 01:24. |
| de | Who was sent off? | 160s | answered | answered | yes | Rúben Dias (Manchester City) was sent off. |
| de | Who scored the winning goal? | 160s | answered | answered | yes | Marcel Sabitzer scored the winning goal for Borussia Dortmund at 02:12. |
| de | Has anyone been sent off? | 100s | not_mentioned | not_mentioned | yes | No one has been sent off in the commentary so far; only a yellow card was shown to Joško Gvardiol. |
| de | Did Foden score? | 160s | not_mentioned | not_mentioned | yes | The provided commentary does not mention Foden scoring; it only states he made an assist for Haaland's goal. |
| es | Who scored first? | 190s | answered | answered | no | Federico Valverde scored the first goal for Real Madrid at 00:54. |
| es | Who equalised for Bayern? | 190s | answered | answered | yes | Harry Kane equalised for FC Bayern München at 01:56. |
| es | Was there a penalty? | 190s | answered | answered | yes | No, there was no penalty awarded despite the VAR review of Rüdiger's potential handball. |
| es | Who got a yellow card? | 190s | answered | answered | yes | Dayot Upamecano (FC Bayern München) received a yellow card at 00:40 for knocking down Vinícius in a counter-at |
| es | Who scored the winner? | 190s | answered | answered | yes | Federico Valverde scored the winning goal for Real Madrid at 02:40. |
| es | Has anyone scored? | 45s | not_mentioned | not_mentioned | yes | No goals have been mentioned in the commentary so far (00:45). |
| es | Did Mbappé score? | 190s | not_mentioned | not_mentioned | yes | Mbappé is listed in the lineup but has not been mentioned as scoring in the commentary so far. |
| fr | Who scored first? | 155s | answered | answered | yes | Désiré Doué of Paris Saint-Germain scored the first goal at 00:52. |
| fr | Who equalised for Liverpool? | 155s | answered | answered | no | Jeremie Frimpong scored the goal that equalized for Liverpool. |
| fr | Who took the penalty? | 155s | answered | answered | no | Virgil van Dijk took the penalty for Liverpool. |
| fr | Who was booked? | 155s | answered | answered | yes | Alexis Mac Allister (Liverpool) was booked at 01:08. |
| fr | Has there been a penalty? | 100s | not_mentioned | not_mentioned | yes | No penalty has been mentioned in the commentary so far (01:40). The events recorded include goals, a yellow ca |
| fr | Did Salah score? | 155s | not_mentioned | not_mentioned | yes | Mohamed Salah has not been mentioned as scoring in the commentary so far. |
| it | Who scored first? | 155s | answered | answered | yes | Dušan Vlahović (Juventus) scored the first goal at 00:52. |
| it | Who equalised for Milan? | 155s | answered | answered | yes | Adrien Rabiot scored the equalising goal for AC Milan at 01:22. |
| it | Who took the penalty? | 155s | answered | answered | no | Federico Gatti (Juventus) took the penalty kick for AC Milan at 02:08. |
| it | Who got a yellow card? | 155s | answered | answered | yes | Fikayo Tomori (AC Milan) received a yellow card at 00:38. |
| it | Was there a penalty? | 100s | not_mentioned | not_mentioned | yes | No penalty has been mentioned in the commentary so far; the match is currently scoreless after Rabiot's equali |
| it | Did Leão score? | 155s | not_mentioned | not_mentioned | yes | Leão did not score in this match; the goals were scored by Dušan Vlahović (Juventus), Adrien Rabiot (AC Milan) |

# Split: dev (used while building the glossary)

## Translation quality (chrF++ / BLEU)

| Lang | Plain MT on reference | + names & glossary | Plain MT on ASR text | Full system | Whisper translate |
|---|---|---|---|---|---|
| ar | 34.2 / 9.5 | 63.4 / 40.0 | 29.0 / 7.4 | 56.6 / 25.6 | 20.2 |
| de | 51.2 / 30.3 | 68.5 / 42.4 | 46.5 / 21.6 | 63.0 / 33.4 | 31.6 |
| es | 47.5 / 20.2 | 61.9 / 36.5 | 38.4 / 9.7 | 58.3 / 29.0 | 31.4 |
| fr | 53.8 / 25.9 | 65.2 / 39.3 | 42.9 / 13.5 | 61.3 / 34.7 | 35.1 |
| it | 46.2 / 21.9 | 58.7 / 34.2 | 38.3 / 12.2 | 54.2 / 26.0 | 25.3 |

## Name accuracy (share of name mentions spelled exactly as in the lineup)

| Lang | Mentions | ASR text | + hotwords | After correction | English, plain MT | English, system | Correct fixes | False fixes |
|---|---|---|---|---|---|---|---|---|
| ar | 26 | 96.2% | – | 100.0% | 7.7% | 100.0% | 15 | 0 |
| de | 25 | 60.0% | – | 92.0% | 48.0% | 92.0% | 8 | 0 |
| es | 27 | 37.0% | – | 100.0% | 33.3% | 100.0% | 21 | 0 |
| fr | 21 | 47.6% | – | 100.0% | 52.4% | 100.0% | 13 | 0 |
| it | 23 | 47.8% | – | 100.0% | 43.5% | 100.0% | 12 | 0 |

## Name-protection strategy (system on ASR text)

| Lang | none chrF / names | latin chrF / names | placeholder chrF / names |
|---|---|---|---|
| ar | 35.1 / 30.8% | 55.9 / 100.0% | 56.6 / 100.0% |
| de | 50.0 / 84.0% | 64.4 / 84.0% | 63.0 / 92.0% |
| es | 47.1 / 100.0% | 59.0 / 100.0% | 58.3 / 100.0% |
| fr | 49.0 / 100.0% | 60.5 / 95.2% | 61.3 / 100.0% |
| it | 39.7 / 82.6% | 53.7 / 78.3% | 54.2 / 100.0% |

## Speech recognition (audio mode, Whisper on rendered audio)

| Lang | WER plain | WER + hotwords | CER + hotwords | Offline RTF | Names: ASR / + hotwords / + correction / English | chrF++ Touchline | chrF++ Whisper translate |
|---|---|---|---|---|---|---|---|
| ar | 30.4% | 22.6% | 6.1% | 0.28 | 50.0% / 84.6% / 92.3% / 88.5% | 47.0 | 20.2 |
| de | 24.4% | 11.9% | 5.2% | 0.3 | 36.0% / 72.0% / 72.0% / 72.0% | 54.9 | 31.6 |
| es | 15.2% | 10.5% | 4.3% | 0.32 | 59.3% / 77.8% / 81.5% / 81.5% | 49.9 | 31.4 |
| fr | 29.1% | 25.8% | 7.6% | 0.3 | 47.6% / 90.5% / 90.5% / 90.5% | 52.1 | 35.1 |
| it | 38.1% | 25.4% | 4.7% | 0.3 | 56.5% / 78.3% / 91.3% / 91.3% | 43.8 | 25.3 |

Arabic WER by variety: msa: plain 24.7%, + hotwords 21.9%; egy: plain 40.5%, + hotwords 23.8%.

## Real-time streaming latency (audio fed at 1x through the live session)

| Lang | ASR p50 | Grouping p50 | Glossary p50 | MT p50 | End-to-end p50 / p95 | Subtitles | All <= 2 lines | chrF++ streamed |
|---|---|---|---|---|---|---|---|---|
| ar | – | – | – | – | – / – | – | – | – |
| de | – | – | – | – | – / – | – | – | – |
| es | – | – | – | – | – / – | – | – | – |
| fr | – | – | – | – | – / – | – | – | – |
| it | – | – | – | – | – / – | – | – | – |

Text-path stage timings (median): ar: glossary 2.1 ms, MT 222 ms, de: glossary 2.1 ms, MT 259 ms, es: glossary 3.6 ms, MT 240 ms, fr: glossary 3.0 ms, MT 231 ms, it: glossary 2.1 ms, MT 276 ms

## Live pipeline, all languages (scripted test-double recogniser)

| Lang | Subtitles | All cues <= 2 lines x 42 chars | chrF++ streaming | chrF++ whole utterances | Glossary p50 | MT p50 / p95 |
|---|---|---|---|---|---|---|
| ar | 23 | yes | 54.3 | 56.6 | 1.0 ms | 150 / 436 ms |
| de | 31 | yes | 60.3 | 63.0 | 1.0 ms | 89 / 303 ms |
| es | 33 | yes | 55.1 | 58.3 | 1.0 ms | 86 / 191 ms |
| fr | 30 | yes | 60.8 | 61.3 | 1.0 ms | 60 / 191 ms |
| it | 31 | yes | 50.2 | 54.2 | 1.0 ms | 68 / 406 ms |

Offline answerer (no LLM), same questions: accuracy 97.4%, answerable 96.3%, abstention recall 100.0%, false answers 0.0%.

## Questions (RAG)

Mode: llm (gemini-3.5-flash). n=38. Accuracy 97.4%, answerable accuracy 100.0%, abstention recall 90.9%, false answers 9.1%, median latency 1.76s.

| Lang | Question | As of | Expected | Got | Correct | Answer |
|---|---|---|---|---|---|---|
| ar | Who scored first? | 205s | answered | answered | yes | Mahmoud Trezeguet scored first for Al Ahly at 00:50 to put them ahead 1-0. |
| ar | Who scored Zamalek's goal? | 205s | answered | answered | yes | Seifeddine Jaziri scored Zamalek's equalizer from a penalty kick at 01:34. |
| ar | Who was sent off? | 205s | answered | answered | yes | Mahmoud Hamdy of Zamalek was sent off after receiving a red card at (02:22) for a foul on Emam Ashour. |
| ar | Has there been a red card? | 120s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far (up to 02:00). |
| ar | Who scored the winning goal? | 205s | answered | answered | yes | Mohamed Magdy Afsha scored the winning goal for Al Ahly with a rocket from outside the box at (02:38), making  |
| ar | Who came on for Al Ahly? | 205s | answered | answered | yes | Mohamed Magdy Afsha came on for Marwan Attia for Al Ahly at 02:06. |
| ar | Did Zizo score? | 205s | not_mentioned | answered | no | No, Zizo did not score. He had a strong shot saved by Zamalek keeper Mohamed Awad at 00:24, while Al Ahly's go |
| de | Who scored first? | 205s | answered | answered | yes | Serhou Guirassy scored first for Borussia Dortmund at 00:50, putting them ahead 0-1. |
| de | Who scored the penalty? | 205s | answered | answered | yes | Harry Kane scored the penalty at (01:34) to make it 1-1. The commentary noted "Kein verwandelt eiskalt" (mistr |
| de | Why was Emre Can sent off? | 205s | answered | answered | yes | Emre Can was sent off with a red card at 02:22 after committing a professional foul (Notbremse) against Harry  |
| de | Has there been a red card? | 120s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far (up to 02:00). The only card reported was a yellow car |
| de | Who scored Bayern's second goal? | 205s | answered | answered | yes | Jamal Musiala scored Bayern's second goal at (02:38) with a chip over Gregor Kobel to give Bayern a 2-1 lead. |
| de | Did Kimmich get booked? | 205s | not_mentioned | not_mentioned | yes | It has not been mentioned in the commentary so far whether Joshua Kimmich received a card. |
| de | Who came on for Dortmund? | 205s | answered | answered | yes | Maximilian Beier came on as a substitute for Borussia Dortmund, replacing Karim Adeyemi at (02:06). |
| es | Who scored first? | 240s | answered | answered | yes | Kylian Mbappé scored the first goal of the match for Real Madrid at (00:52). |
| es | Who scored first? | 40s | not_mentioned | not_mentioned | yes | It has not been mentioned in the commentary yet whether anyone has scored. |
| es | Who got a red card? | 240s | answered | answered | yes | Ronald Araújo received a direct red card at (02:34) for a tackle on Vinícius. |
| es | What did the commentator say about the red card? | 240s | answered | answered | yes | The commentator said it was a direct red card to Araújo for a tackle on Vinícius (02:34). |
| es | Has anyone been sent off? | 100s | not_mentioned | not_mentioned | yes | It has not been mentioned in the commentary yet whether anyone has been sent off. |
| es | How did Barcelona equalise? | 240s | answered | answered | yes | Barcelona equalised through a penalty scored by Robert Lewandowski after Rüdiger fouled him in the area (01:34 |
| es | Who scored the winning goal? | 240s | answered | answered | yes | Jude Bellingham scored the winning goal to put Real Madrid ahead 2-1 at (03:02). |
| es | Who came on for Real Madrid? | 240s | answered | answered | yes | Rodrygo came on for Real Madrid as a substitute at 02:20. |
| es | Did Haaland score? | 240s | not_mentioned | not_mentioned | yes | Haaland has not been mentioned in the commentary yet. |
| es | What was the score at half-time? | 240s | answered | answered | yes | At half-time, the score was one-one (02:02). |
| fr | Who opened the scoring? | 210s | answered | answered | yes | Khvicha Kvaratskhelia opened the scoring for Paris Saint-Germain at (00:52). |
| fr | Did Marseille score from the penalty? | 210s | answered | answered | yes | No, Marseille did not score from the penalty; Chevalier saved Mason Greenwood's penalty kick at (01:36). |
| fr | Who was sent off? | 210s | answered | answered | yes | Leonardo Balerdi from Olympique de Marseille was sent off with a red card following a second yellow card after |
| fr | Who was sent off? | 120s | not_mentioned | not_mentioned | yes | No player has been sent off in the commentary so far up to stream time 02:00. |
| fr | Who equalised for Marseille? | 210s | answered | answered | yes | Amine Gouiri equalised for Marseille with a volley at 02:26 to bring the score to 1-1. |
| fr | Who scored the winner? | 210s | answered | answered | yes | Ousmane Dembélé scored the winning goal for Paris Saint-Germain at 02:58 (S59), putting Paris ahead 2-1, which |
| fr | Did Mbappé play? | 210s | not_mentioned | not_mentioned | yes | Kylian Mbappé has not been mentioned in the setup or commentary up to 03:30. |
| it | Who scored first? | 190s | answered | partial | yes | Goal by Lautaro Martínez (Inter) at 00:50. The commentator: "Goal, Lautaro Martínez head on the cross of Dimar |
| it | Who took the penalty for Juventus? | 190s | answered | partial | yes | The penalty at 01:54 was followed by a goal by Kenan Yıldız at 02:08. The commentator: "Yıldız from the spot,  |
| it | Who was sent off? | 190s | answered | partial | yes | Red card by Federico Gatti (Juventus) at 02:24. The commentator: "Red card Gatti, second yellow card for the i |
| it | Has anyone been sent off? | 90s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far (up to 01:30). |
| it | How did Thuram score? | 190s | answered | partial | yes | Goal by Marcus Thuram (Inter) at 02:40. The commentator: "Goal of Inter, bicycle kick of Thuram, two-one." |
| it | Did Juventus hit the woodwork? | 190s | answered | partial | yes | (01:38) "Substitution in Juventus, enters Openda, exits Vlahović." (01:54) "Penalty for Juve, Bastoni brings d |
| it | Did Barella score? | 190s | not_mentioned | not_mentioned | yes | No goal for Nicolò Barella has been mentioned in the commentary so far (up to 03:10). |

## Questions with a local LLM (Ollama qwen3.5:4b)

38 of 38 answered by the local model. Accuracy 94.7%, answerable accuracy 92.6%, abstention recall 100.0%, false answers 0.0%, median latency 52.0s.

| Lang | Question | As of | Expected | Got | Correct | Answer |
|---|---|---|---|---|---|---|
| ar | Who scored first? | 205s | answered | answered | yes | Mahmoud Trezeguet of Al Ahly scored the first goal at 00:50. |
| ar | Who scored Zamalek's goal? | 205s | answered | answered | yes | Seifeddine Jaziri scored Zamalek's goal from the penalty spot. |
| ar | Who was sent off? | 205s | answered | answered | yes | Mahmoud Hamdy (Zamalek) was sent off. |
| ar | Has there been a red card? | 120s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far; only one yellow card was shown. |
| ar | Who scored the winning goal? | 205s | answered | answered | yes | Mohamed Magdy Afsha (Al Ahly) scored the winning goal at 02:38 to make it 2-1. |
| ar | Who came on for Al Ahly? | 205s | answered | answered | yes | Mohamed Magdy Afsha came on for Marwan Attia at 02:06. |
| ar | Did Zizo score? | 205s | not_mentioned | not_mentioned | yes | Zizo did not score; he scored for Al Ahly in the first half, but there is no mention of him scoring later in t |
| de | Who scored first? | 205s | answered | answered | yes | Serhou Guirassy of Borussia Dortmund scored the first goal at 00:50. |
| de | Who scored the penalty? | 205s | answered | not_mentioned | no | The transcript does not explicitly state who scored the penalty; it only mentions that Waldemar Anton took the |
| de | Why was Emre Can sent off? | 205s | answered | answered | yes | Emre Can was sent off for a professional foul against Harry Kane. |
| de | Has there been a red card? | 120s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far; only one yellow card for Nico Schlotterbeck is record |
| de | Who scored Bayern's second goal? | 205s | answered | answered | yes | Jamal Musiala scored Bayern's second goal. |
| de | Did Kimmich get booked? | 205s | not_mentioned | not_mentioned | yes | The provided commentary does not mention whether Joshua Kimmich received a booking. |
| de | Who came on for Dortmund? | 205s | answered | answered | yes | Maximilian Beier came on for Karim Adeyemi. |
| es | Who scored first? | 240s | answered | answered | yes | Kylian Mbappé (Real Madrid) scored the first goal at 00:52. |
| es | Who scored first? | 40s | not_mentioned | not_mentioned | yes | The commentary so far does not mention any goals being scored. |
| es | Who got a red card? | 240s | answered | answered | yes | Ronald Araújo (FC Barcelona) received a red card at 02:34. |
| es | What did the commentator say about the red card? | 240s | answered | answered | yes | The commentator stated that Ronald Araújo received a direct red card for a tackle on Vinícius. |
| es | Has anyone been sent off? | 100s | not_mentioned | not_mentioned | yes | No one has been sent off yet; the transcript mentions yellow cards and a penalty but no red card. |
| es | How did Barcelona equalise? | 240s | answered | answered | yes | Barcelona equalised when Robert Lewandowski scored from the penalty spot after Antonio Rüdiger knocked him dow |
| es | Who scored the winning goal? | 240s | answered | answered | yes | Kylian Mbappé scored the first goal and Jude Bellingham scored the second, which was the winning goal for Real |
| es | Who came on for Real Madrid? | 240s | answered | answered | yes | Rodrygo came on for Arda Güler at the 02:20 mark. |
| es | Did Haaland score? | 240s | not_mentioned | not_mentioned | yes | Haaland has not been mentioned in the commentary so far. |
| es | What was the score at half-time? | 240s | answered | answered | yes | The score at half-time was 1-1. |
| fr | Who opened the scoring? | 210s | answered | answered | yes | Khvicha Kvaratskhelia opened the scoring for Paris Saint-Germain at 00:52. |
| fr | Did Marseille score from the penalty? | 210s | answered | not_mentioned | no | The provided commentary does not mention whether Marseille scored from the penalty; it only states that Cheval |
| fr | Who was sent off? | 210s | answered | answered | yes | Leonardo Balerdi (Olympique de Marseille) was sent off. |
| fr | Who was sent off? | 120s | not_mentioned | not_mentioned | yes | No player has been sent off in the commentary so far (02:00). The transcript mentions yellow cards, goals, sav |
| fr | Who equalised for Marseille? | 210s | answered | answered | yes | Amine Gouiri scored the equalizing goal for Marseille at 02:26. |
| fr | Who scored the winner? | 210s | answered | answered | yes | Ousmane Dembélé scored the winning goal for Paris Saint-Germain at 02:58. |
| fr | Did Mbappé play? | 210s | not_mentioned | not_mentioned | yes | Mbappé was not mentioned in the commentary or provided setup; he is not listed in the Paris Saint-Germain line |
| it | Who scored first? | 190s | answered | answered | yes | Lautaro Martínez scored the first goal for Inter at 00:50. |
| it | Who took the penalty for Juventus? | 190s | answered | answered | yes | Kenan Yıldız took the penalty for Juventus. |
| it | Who was sent off? | 190s | answered | answered | yes | Federico Gatti (Juventus) was sent off in the 2nd half. |
| it | Has anyone been sent off? | 90s | not_mentioned | not_mentioned | yes | No one has been sent off yet; the transcript only mentions a yellow card for Locatelli and no red cards have o |
| it | How did Thuram score? | 190s | answered | answered | yes | Thuram scored in the second half with a bicycle kick to make it 2-1 for Inter. |
| it | Did Juventus hit the woodwork? | 190s | answered | answered | yes | Yes, Kenan Yıldız's shot from the penalty spot hit the post (woodwork) before becoming a goal. |
| it | Did Barella score? | 190s | not_mentioned | not_mentioned | yes | Barella did not score; the goal was scored by Lautaro Martínez. |
