# Evaluation results

Generated 2026-11-28 12:46. ASR model: small.


# Split: test (held-out, never used for tuning)

## Translation quality (chrF++ / BLEU)

| Lang | Plain MT on reference | + names & glossary | Plain MT on ASR text | Full system | Whisper translate |
|---|---|---|---|---|---|
| ar | 37.8 / 16.4 | 65.5 / 39.4 | 29.3 / 4.3 | 58.0 / 24.6 | – |
| de | 49.7 / 22.7 | 59.7 / 28.4 | 39.6 / 9.3 | 53.6 / 19.4 | – |
| es | 44.3 / 14.0 | 49.9 / 17.9 | 37.0 / 11.3 | 44.1 / 13.0 | – |
| fr | 53.3 / 33.1 | 61.2 / 35.6 | 45.5 / 21.2 | 56.7 / 30.6 | – |
| it | 48.2 / 17.3 | 54.9 / 28.9 | 40.1 / 10.7 | 51.8 / 22.3 | – |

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
| es | 42.1 / 89.5% | 47.3 / 89.5% | 44.1 / 89.5% |
| fr | 47.7 / 72.2% | 51.9 / 77.8% | 56.7 / 88.9% |
| it | 44.9 / 100.0% | 51.9 / 100.0% | 51.8 / 100.0% |

## Speech recognition and latency (audio mode)

| Lang | WER plain | WER + hotwords | CER | ASR p50 | Grouping p50 | Glossary p50 | MT p50 | End-to-end p50 / p95 |
|---|---|---|---|---|---|---|---|---|
| ar | – | – | – | – | – | – | – | – / – |
| de | – | – | – | – | – | – | – | – / – |
| es | – | – | – | – | – | – | – | – / – |
| fr | – | – | – | – | – | – | – | – / – |
| it | – | – | – | – | – | – | – | – / – |

Text-path stage timings (median): ar: glossary 2.8 ms, MT 95 ms, de: glossary 2.1 ms, MT 102 ms, es: glossary 2.4 ms, MT 100 ms, fr: glossary 2.3 ms, MT 95 ms, it: glossary 2.1 ms, MT 122 ms

## Live pipeline, all languages (scripted test-double recogniser)

| Lang | Subtitles | All cues <= 2 lines x 42 chars | chrF++ streaming | chrF++ whole utterances | Glossary p50 | MT p50 / p95 |
|---|---|---|---|---|---|---|
| ar | 23 | yes | 51.8 | 58.0 | 1.0 ms | 50 / 126 ms |
| de | 21 | yes | 50.6 | 53.6 | 1.0 ms | 55 / 109 ms |
| es | 25 | yes | 43.7 | 44.1 | 1.0 ms | 70 / 154 ms |
| fr | 24 | yes | 53.8 | 56.7 | 1.0 ms | 42 / 109 ms |
| it | 22 | yes | 50.2 | 51.8 | 1.0 ms | 60 / 119 ms |

## Questions (RAG)

Mode: offline (no LLM). n=31. Accuracy 80.6%, answerable accuracy 71.4%, abstention recall 100.0%, false answers 0.0%, median latency 0.01s.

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
| es | Who scored first? | 190s | answered | partial | no | Goal by Dayot Upamecano (FC Bayern München) at 00:54. The commentator: "Goal, Belingan tops near post, one to  |
| es | Who equalised for Bayern? | 190s | answered | partial | no | Goal by Dayot Upamecano (FC Bayern München) at 00:54. The commentator: "Goal, Belingan tops near post, one to  |
| es | Was there a penalty? | 190s | answered | partial | yes | Penalty by Antonio Rüdiger (Real Madrid) at 02:26. The commentator: "There is no penalty, the referee maintain |
| es | Who got a yellow card? | 190s | answered | not_mentioned | no | No yellow card has been mentioned in the commentary so far (up to 03:10). |
| es | Who scored the winner? | 190s | answered | partial | yes | Goal by Federico Valverde (Real Madrid) at 02:40. The commentator: "Valverde stunning goal from outside the ar |
| es | Has anyone scored? | 45s | not_mentioned | not_mentioned | yes | No goal has been mentioned in the commentary so far (up to 00:45). |
| es | Did Mbappé score? | 190s | not_mentioned | not_mentioned | yes | No goal for Kylian Mbappé has been mentioned in the commentary so far (up to 03:10). |
| fr | Who scored first? | 155s | answered | partial | yes | Goal by Désiré Doué (Paris Saint-Germain) at 00:52. The commentator: "Goal, Doué chew Konaté and trumpet Aliss |
| fr | Who equalised for Liverpool? | 155s | answered | not_mentioned | no | No goal has been mentioned in the commentary so far (up to 02:35). |
| fr | Who took the penalty? | 155s | answered | partial | yes | No, no goal is reported straight after the penalty at 01:54. Next, the commentator said: "Dembélé transforms t |
| fr | Who was booked? | 155s | answered | partial | yes | Yellow card by Alexis Mac Allister (Liverpool) at 01:08. The commentator: "Yellow card for Mac Allister, guilt |
| fr | Has there been a penalty? | 100s | not_mentioned | not_mentioned | yes | No penalty has been mentioned in the commentary so far (up to 01:40). |
| fr | Did Salah score? | 155s | not_mentioned | not_mentioned | yes | No goal for Mohamed Salah has been mentioned in the commentary so far (up to 02:35). |
| it | Who scored first? | 155s | answered | partial | yes | Goal by Dušan Vlahović (Juventus) at 00:52. The commentator: "Goal of Juventus, left Vlahović under the cross, |
| it | Who equalised for Milan? | 155s | answered | partial | no | Goal by Christian Pulisic (AC Milan) at 02:08. The commentator: "Pulisic from the spot, goal, Milan ahead two- |
| it | Who took the penalty? | 155s | answered | partial | yes | The penalty at 01:54 was followed by a goal by Christian Pulisic at 02:08. The commentator: "Pulisic from the  |
| it | Who got a yellow card? | 155s | answered | partial | yes | Yellow card by Fikayo Tomori (AC Milan) at 00:38. The commentator: "Yellow card for Tomori, late intervention  |
| it | Was there a penalty? | 100s | not_mentioned | not_mentioned | yes | No penalty has been mentioned in the commentary so far (up to 01:40). |
| it | Did Leão score? | 155s | not_mentioned | not_mentioned | yes | No goal for Rafael Leão has been mentioned in the commentary so far (up to 02:35). |

# Split: dev (used while building the glossary)

## Translation quality (chrF++ / BLEU)

| Lang | Plain MT on reference | + names & glossary | Plain MT on ASR text | Full system | Whisper translate |
|---|---|---|---|---|---|
| ar | 34.2 / 9.5 | 63.4 / 40.0 | 29.0 / 7.4 | 56.6 / 25.6 | – |
| de | 51.2 / 30.3 | 68.5 / 42.4 | 46.5 / 21.6 | 63.0 / 33.4 | – |
| es | 47.5 / 20.2 | 61.9 / 36.5 | 38.4 / 9.7 | 58.3 / 29.0 | – |
| fr | 53.8 / 25.9 | 65.2 / 39.3 | 42.9 / 13.5 | 61.3 / 34.7 | – |
| it | 46.2 / 21.9 | 58.7 / 34.2 | 38.3 / 12.2 | 54.2 / 26.0 | – |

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

## Speech recognition and latency (audio mode)

| Lang | WER plain | WER + hotwords | CER | ASR p50 | Grouping p50 | Glossary p50 | MT p50 | End-to-end p50 / p95 |
|---|---|---|---|---|---|---|---|---|
| ar | – | – | – | – | – | – | – | – / – |
| de | – | – | – | – | – | – | – | – / – |
| es | – | – | – | – | – | – | – | – / – |
| fr | – | – | – | – | – | – | – | – / – |
| it | – | – | – | – | – | – | – | – / – |

Text-path stage timings (median): ar: glossary 2.2 ms, MT 134 ms, de: glossary 2.5 ms, MT 267 ms, es: glossary 3.0 ms, MT 195 ms, fr: glossary 1.4 ms, MT 139 ms, it: glossary 1.5 ms, MT 236 ms

## Live pipeline, all languages (scripted test-double recogniser)

| Lang | Subtitles | All cues <= 2 lines x 42 chars | chrF++ streaming | chrF++ whole utterances | Glossary p50 | MT p50 / p95 |
|---|---|---|---|---|---|---|
| ar | 23 | yes | 54.3 | 56.6 | 1.0 ms | 150 / 436 ms |
| de | 31 | yes | 60.3 | 63.0 | 1.0 ms | 89 / 303 ms |
| es | 33 | yes | 55.1 | 58.3 | 1.0 ms | 86 / 191 ms |
| fr | 30 | yes | 60.8 | 61.3 | 1.0 ms | 60 / 191 ms |
| it | 31 | yes | 50.2 | 54.2 | 1.0 ms | 68 / 406 ms |

## Questions (RAG)

Mode: offline (no LLM). n=38. Accuracy 97.4%, answerable accuracy 96.3%, abstention recall 100.0%, false answers 0.0%, median latency 0.01s.

| Lang | Question | As of | Expected | Got | Correct | Answer |
|---|---|---|---|---|---|---|
| ar | Who scored first? | 205s | answered | partial | yes | Goal by Mahmoud Trezeguet (Al Ahly) at 00:50. The commentator: "Goal Trezeguet puts it top corner one-nil for  |
| ar | Who scored Zamalek's goal? | 205s | answered | partial | yes | Goal by Seifeddine Jaziri (Zamalek) at 01:34. The commentator: "Jaziri repays penalty scores equaliser to Zama |
| ar | Who was sent off? | 205s | answered | partial | yes | Red card by Mahmoud Hamdy (Zamalek) at 02:22. The commentator: "Red card Hamdy is sent off after foul on Emam  |
| ar | Has there been a red card? | 120s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far (up to 02:00). |
| ar | Who scored the winning goal? | 205s | answered | partial | yes | Goal by Mohamed Magdy Afsha (Al Ahly) at 02:38. The commentator: "Goal Afsha rocket from from outside the box  |
| ar | Who came on for Al Ahly? | 205s | answered | partial | yes | Substitution by Mohamed Magdy Afsha (Al Ahly) at 02:06. The commentator: "Substitution in Al Ahly rows enters  |
| ar | Did Zizo score? | 205s | not_mentioned | not_mentioned | yes | No goal for Ahmed Sayed Zizo has been mentioned in the commentary so far (up to 03:25). |
| de | Who scored first? | 205s | answered | partial | yes | Goal by Serhou Guirassy (Borussia Dortmund) at 00:50. The commentator: "Goal for Dortmund, Guirassy pushes in  |
| de | Who scored the penalty? | 205s | answered | partial | no | The penalty at 01:20 was followed by a goal by Waldemar Anton at 01:34. The commentator: "No scores coolly, on |
| de | Why was Emre Can sent off? | 205s | answered | partial | yes | Red card by Emre Can (Borussia Dortmund) at 02:22. The commentator: "Red card, Emre Can is sent off after the  |
| de | Has there been a red card? | 120s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far (up to 02:00). |
| de | Who scored Bayern's second goal? | 205s | answered | partial | yes | Goal by Jamal Musiala (FC Bayern München) at 02:38. The commentator: "Musiala with the chip via Kobel, goal, t |
| de | Did Kimmich get booked? | 205s | not_mentioned | not_mentioned | yes | No yellow card for Joshua Kimmich has been mentioned in the commentary so far (up to 03:25). |
| de | Who came on for Dortmund? | 205s | answered | partial | yes | Substitution by Maximilian Beier (Borussia Dortmund) at 02:06. The commentator: "Substitution at BVB, Beier co |
| es | Who scored first? | 240s | answered | partial | yes | Goal by Kylian Mbappé (Real Madrid) at 00:52. The commentator: "Goal, stunning goal of Mbappé, fires it in the |
| es | Who scored first? | 40s | not_mentioned | not_mentioned | yes | No goal has been mentioned in the commentary so far (up to 00:40). |
| es | Who got a red card? | 240s | answered | partial | yes | Red card by Ronald Araújo (FC Barcelona) at 02:34. The commentator: "Red card direct to Araújo by a tackle to  |
| es | What did the commentator say about the red card? | 240s | answered | partial | yes | Red card by Ronald Araújo (FC Barcelona) at 02:34. The commentator: "Red card direct to Araújo by a tackle to  |
| es | Has anyone been sent off? | 100s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far (up to 01:40). |
| es | How did Barcelona equalise? | 240s | answered | partial | yes | Goal by Robert Lewandowski (FC Barcelona) at 01:48. The commentator: "Lewandowski from the spot, goal, equalis |
| es | Who scored the winning goal? | 240s | answered | partial | yes | Goal by Jude Bellingham (Real Madrid) at 03:02. The commentator: "Bellingham receives in edge of the box, cuts |
| es | Who came on for Real Madrid? | 240s | answered | partial | yes | Substitution by Rodrygo (Real Madrid) at 02:20. The commentator: "Substitution in Madrid, enter Rodrygo and ex |
| es | Did Haaland score? | 240s | not_mentioned | not_mentioned | yes | Haaland hasn't been mentioned in the commentary so far (up to 04:00). |
| es | What was the score at half-time? | 240s | answered | partial | yes | Real Madrid 1-1 FC Barcelona, counting the goals detected in the commentary up to 02:02. |
| fr | Who opened the scoring? | 210s | answered | partial | yes | Goal by Khvicha Kvaratskhelia (Paris Saint-Germain) at 00:52. The commentator: "Goal, Kvaratskhelia hits in th |
| fr | Did Marseille score from the penalty? | 210s | answered | partial | yes | No, no goal is reported straight after the penalty at 01:22. Next, the commentator said: "Greenwood is startin |
| fr | Who was sent off? | 210s | answered | partial | yes | Red card by Leonardo Balerdi (Olympique de Marseille) at 02:42. The commentator: "Red card for Balerdi, second |
| fr | Who was sent off? | 120s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far (up to 02:00). |
| fr | Who equalised for Marseille? | 210s | answered | partial | yes | Goal by Amine Gouiri (Olympique de Marseille) at 02:26. The commentator: "Goal of Marseille, Gouiri equaliser  |
| fr | Who scored the winner? | 210s | answered | partial | yes | Goal by Ousmane Dembélé (Paris Saint-Germain) at 02:58. The commentator: "Dembélé, nutmeg, knock, into the bac |
| fr | Did Mbappé play? | 210s | not_mentioned | not_mentioned | yes | Mbappé hasn't been mentioned in the commentary so far (up to 03:30). |
| it | Who scored first? | 190s | answered | partial | yes | Goal by Lautaro Martínez (Inter) at 00:50. The commentator: "Goal, Lautaro Martínez head on the cross of Dimar |
| it | Who took the penalty for Juventus? | 190s | answered | partial | yes | The penalty at 01:54 was followed by a goal by Kenan Yıldız at 02:08. The commentator: "Yıldız from the spot,  |
| it | Who was sent off? | 190s | answered | partial | yes | Red card by Federico Gatti (Juventus) at 02:24. The commentator: "Red card Gatti, second yellow card for the i |
| it | Has anyone been sent off? | 90s | not_mentioned | not_mentioned | yes | No red card has been mentioned in the commentary so far (up to 01:30). |
| it | How did Thuram score? | 190s | answered | partial | yes | Goal by Marcus Thuram (Inter) at 02:40. The commentator: "Goal of Inter, bicycle kick of Thuram, two-one." |
| it | Did Juventus hit the woodwork? | 190s | answered | partial | yes | (01:38) "Substitution in Juventus, enters Openda, exits Vlahović." (01:54) "Penalty for Juve, Bastoni brings d |
| it | Did Barella score? | 190s | not_mentioned | not_mentioned | yes | No goal for Nicolò Barella has been mentioned in the commentary so far (up to 03:10). |
