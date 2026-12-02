# Game design

Pinoselay is a top-down 2D arena. Breakers capture an energy core and deliver it to their own pad. Eliminations matter, but the match is about the core.

Delivery scores 100. An elimination scores 20. An assist scores 10. Holding a control station scores 30. A defensive objective scores 15. The default match lasts 5 minutes or until a side reaches 500. A tied score can enter 60 seconds of overtime when overtime is enabled. Values live in `config/scoring/default.json` and `config/game_modes/modes.json`.

The carrier moves at 85% speed. Overload rises by 8 per second and forces a drop at 100. Transferring to a teammate keeps the overload. A dropped core returns home after 10 unattended seconds. Slot 0 is a valid owner.

Characters are VOLT, TITAN, PHANTOM, PULSE, FORGE, and NOVA. Their health, energy, and speed match the roster JSON. Abilities spend energy and start cooldowns only when the handler succeeds. Difficulty changes AI reaction, aim error, and decision rate. It does not add health or damage.

Cooperative matches lock the core and defend a reactor. Survival removes respawns and caps active enemies. Practice and tutorial do not end by score and do not grant competitive experience.
