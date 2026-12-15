# Tommy eval report — 2026-12-15 09:19 IST

**brain:** qwen3.5:4b via Ollama · **stt:** parakeet · **turn:** smart · **commands:** 85 · **recorded:** 0 · **conditions:** clean,noise,babble

## Targets (PLAN.md §2)

| Target | Measured | Goal | Met |
|---|---|---|---|
| Fast path: end of speech -> action starts, p95 | 938 | 500 | **no** |
| LLM path: end of speech -> first audio, p95 | 5340 | 1200 | **no** |
| Word error rate, quiet room | 6.3% | 6.0% | **no** |
| Intent accuracy / task success, all conditions | 78.8% | 95.0% | **no** |

## By condition

| Condition | Commands | Correct | WER | Missed | Cut off | End of turn p50/p95 ms | Speech-to-text p50/p95 ms |
|---|---|---|---|---|---|---|---|
| babble | 85 | 78.8% | 6.9% | 0 | 2 | 256 / 1378 | 121 / 496 |
| clean | 85 | 78.8% | 6.3% | 0 | 3 | 255 / 654 | 114 / 235 |
| noise | 85 | 78.8% | 4.8% | 0 | 3 | 254 / 604 | 115 / 242 |

## By path

| Path | Share | Correct | End of speech → action p50/p95 ms | End of speech → first audio p50/p95 ms |
|---|---|---|---|---|
| fast (rules) | 65.5% | 86.2% | 370 / 938 | - |
| llm | 34.5% | 64.8% | 1869 / 4647 | 2118 / 5340 |

## By skill

| Skill | Commands | Correct | WER | End of speech → action p50/p95 ms |
|---|---|---|---|---|
| assistant.answer | 27 | 66.7% | 7.0% | 1054 / 2984 |
| assistant.cancel | 12 | 75.0% | 12.5% | 362 / 939 |
| assistant.clarify | 15 | 80.0% | 0.0% | 802 / 3323 |
| assistant.confirm | 6 | 100.0% | 0.0% | 370 / 380 |
| assistant.help | 3 | 100.0% | 0.0% | 359 / 363 |
| assistant.smalltalk | 6 | 50.0% | 0.0% | 493 / 659 |
| media.next | 9 | 88.9% | 6.7% | 363 / 1576 |
| media.pause | 9 | 66.7% | 14.3% | 699 / 1212 |
| media.play | 36 | 55.6% | 8.5% | 2241 / 5207 |
| media.previous | 6 | 100.0% | 0.0% | 365 / 370 |
| media.resume | 6 | 100.0% | 0.0% | 361 / 367 |
| media.youtube_play | 15 | 46.7% | 12.6% | 392 / 4160 |
| media.youtube_search | 18 | 83.3% | 7.6% | 382 / 537 |
| system.mute | 6 | 100.0% | 0.0% | 356 / 1268 |
| system.open_app | 24 | 100.0% | 4.3% | 367 / 942 |
| system.quit_app | 6 | 66.7% | 16.7% | 574 / 2176 |
| system.volume_change | 9 | 100.0% | 0.0% | 364 / 3875 |
| system.volume_set | 6 | 100.0% | 0.0% | 378 / 1902 |
| timer.set | 12 | 100.0% | 0.0% | 398 / 764 |
| web.open_url | 12 | 75.0% | 12.1% | 2059 / 2979 |
| web.search | 12 | 100.0% | 0.0% | 391 / 952 |

## Wrong (54)

| Case | Condition | Said | Heard | Expected | Got |
|---|---|---|---|---|---|
| sys-009 | clean | quit chrome | Quid Chrome. | system.quit_app | assistant.answer {} |
| mus-001 | clean | play blinding lights by the weeknd | Play blinding lights by the weakened. | media.play | media.play {'query': 'blinding lights', 'artist': 'the weakened'} |
| mus-004 | clean | play arijit singh songs | Play Arajit Sing Songs. | media.play | media.play {'query': 'arajit sing'} |
| mus-007 | clean | shuffle my liked songs | Shuffle my light songs. | media.play | media.play {'query': 'light', 'type': 'playlist', 'shuffle': True} |
| mus-011 | clean | play the new taylor swift album | Play the new Taylor Swift album. | media.play | media.play {'query': 'Taylor Swift', 'artist': 'Taylor Swift', 'type': 'album'} |
| mus-012 | clean | pause | Bose | media.pause | assistant.clarify {} |
| mus-022 | clean | play that song from the movie interstellar | Play that song from the movie Interstellar. | media.play | media.play {'query': 'Interstellar theme song', 'type': 'playlist'} |
| yt-002 | clean | search youtube for python tutorials | Search YouTube. | media.youtube_search | web.search {'query': 'youtube'} |
| yt-006 | clean | play despacito on youtube | Play Disposito on YouTube. | media.youtube_play | media.youtube_play {'query': 'disposito'} |
| yt-007 | clean | play lofi hip hop radio on youtube | Play Loafy Hip Hop Radio on YouTube. | media.youtube_play | media.youtube_play {'query': 'loafy hip hop radio'} |
| yt-008 | clean | play the dune trailer on youtube | Play the Dune trailer. | media.youtube_play | media.play {'query': 'the dune trailer'} |
| web-005 | clean | open youtube.com | Open YouTubeCom. | web.open_url | assistant.clarify {} |
| ans-001 | clean | what's the weather today | What's the weather today? | assistant.answer | web.search {'query': 'weather today'} |
| ans-002 | clean | will it rain tomorrow in bangalore | Will it rain tomorrow in Bangalore? | assistant.answer | web.search {'query': 'weather forecast Bangalore tomorrow'} |
| ans-008 | clean | who won the match yesterday | Who won the match yesterday? | assistant.answer | web.search {'query': 'match winner yesterday'} |
| ast-005 | clean | stop | Stop it. | assistant.cancel | media.pause {} |
| ast-009 | clean | how's it going | How's it going? | assistant.smalltalk | assistant.clarify {} |
| amb-004 | clean | find me a flight | Find me a flight. | assistant.clarify | assistant.answer {} |
| sys-009 | noise | quit chrome | Quit drone. | system.quit_app | system.quit_app {'app': 'drone'} |
| mus-001 | noise | play blinding lights by the weeknd | Play blinding lights by the weakened. | media.play | media.play {'query': 'blinding lights', 'artist': 'the weakened'} |
| mus-004 | noise | play arijit singh songs | Play Arajit Sing songs. | media.play | media.play {'query': 'arajit sing'} |
| mus-007 | noise | shuffle my liked songs | Shuffle my light songs. | media.play | media.play {'query': 'light', 'type': 'playlist', 'shuffle': True} |
| mus-011 | noise | play the new taylor swift album | Play the new Taylor Swift album. | media.play | media.play {'query': 'Taylor Swift', 'artist': 'Taylor Swift', 'type': 'album'} |
| mus-012 | noise | pause | Bows. | media.pause | assistant.clarify {} |
| mus-022 | noise | play that song from the movie interstellar | Play that song from the movie Interstellar. | media.play | media.play {'query': 'Interstellar theme song', 'type': 'playlist'} |
| yt-002 | noise | search youtube for python tutorials | Search YouTube. | media.youtube_search | web.search {'query': 'youtube'} |
| yt-003 | noise | youtube search f1 highlights | YouTube search F one highlights. | media.youtube_search | media.youtube_search {'query': 'f one highlights'} |
| yt-006 | noise | play despacito on youtube | Play Disposito on YouTube. | media.youtube_play | media.youtube_play {'query': 'disposito'} |
| yt-008 | noise | play the dune trailer on youtube | Play the Dune trailer. | media.youtube_play | media.play {'query': 'the dune trailer'} |
| web-005 | noise | open youtube.com | Open YouTube com. | web.open_url | media.youtube_play {'query': 'YouTube'} |
| ans-001 | noise | what's the weather today | What's the weather today? | assistant.answer | web.search {'query': 'weather today'} |
| ans-002 | noise | will it rain tomorrow in bangalore | Will it rain tomorrow in Bangalore? | assistant.answer | web.search {'query': 'weather forecast Bangalore tomorrow'} |
| ans-008 | noise | who won the match yesterday | who won the match yesterday. | assistant.answer | web.search {'query': 'match winner yesterday'} |
| ast-005 | noise | stop | Stop it. | assistant.cancel | media.pause {} |
| ast-009 | noise | how's it going | How's it going? | assistant.smalltalk | assistant.clarify {} |
| amb-004 | noise | find me a flight | Find me a flight. | assistant.clarify | assistant.answer {} |
| mus-001 | babble | play blinding lights by the weeknd | Play blinding lights by the weakened. | media.play | media.play {'query': 'blinding lights', 'artist': 'the weakened'} |
| mus-003 | babble | play coldplay | Play cold play. | media.play | media.play {'query': 'cold play'} |
| mus-004 | babble | play arijit singh songs | Play Arajit sing songs. | media.play | media.play {'query': 'arajit sing'} |
| mus-007 | babble | shuffle my liked songs | Shuffle my light songs. | media.play | media.play {'query': 'light', 'type': 'playlist', 'shuffle': True} |
| mus-011 | babble | play the new taylor swift album | Play the new Taylor Swift album. | media.play | media.play {'query': 'Taylor Swift', 'artist': 'Taylor Swift', 'type': 'album'} |
| mus-012 | babble | pause | Yeah. | media.pause | assistant.confirm {} |
| mus-019 | babble | skip | Yeah. | media.next | assistant.confirm {} |
| mus-022 | babble | play that song from the movie interstellar | Play that song from the movie Interstellar. | media.play | media.play {'query': 'Interstellar theme song', 'type': 'playlist'} |
| yt-006 | babble | play despacito on youtube | Play Disposito on YouTube. | media.youtube_play | media.youtube_play {'query': 'disposito'} |
| yt-007 | babble | play lofi hip hop radio on youtube | Play Loafy Hip Hop Radio on YouTube. | media.youtube_play | media.youtube_play {'query': 'loafy hip hop radio'} |
| yt-008 | babble | play the dune trailer on youtube | Play the Dune trailer. | media.youtube_play | media.play {'query': 'the dune trailer'} |
| web-005 | babble | open youtube.com | Open YouTubeCom. | web.open_url | assistant.clarify {} |
| ans-001 | babble | what's the weather today | What's the weather today? | assistant.answer | web.search {'query': 'weather today'} |
| ans-002 | babble | will it rain tomorrow in bangalore | Will it rain tomorrow in Bangalore? | assistant.answer | web.search {'query': 'weather forecast Bangalore tomorrow'} |
| ans-008 | babble | who won the match yesterday | Who won the match yesterday? | assistant.answer | web.search {'query': 'match winner yesterday'} |
| ast-005 | babble | stop | Stop it. | assistant.cancel | media.pause {} |
| ast-009 | babble | how's it going | How's it going? | assistant.smalltalk | assistant.clarify {} |
| amb-004 | babble | find me a flight | Find me a flight. | assistant.clarify | assistant.answer {} |
