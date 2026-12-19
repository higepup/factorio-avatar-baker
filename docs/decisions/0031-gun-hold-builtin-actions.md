# 0031 Gun hold: one built-in action per hold, the choice on the action settings
Status: accepted
Context: The owner added a two-handed rifle hold as a panel choice next to the default
one-handed pistol (#45). Changing it must re-render only the gun animations (decision 0027),
and pistol frames rendered before the choice existed must stay valid.
Decision: The hold is an enum `gun_hold` (`pistol` | `rifle`) in the existing action
settings group (`Scene.factorio_avatar_baker_actions`, already outside the shared hash).
Each hold gets its own built-in actions for the gun animations (`poses.GUN_ANIMATIONS`,
those whose contract prop is the gun): pistol keeps the plain key (`idle_with_gun`), rifle
adds `+rifle` (`idle_with_gun+rifle`). `action_for` picks the key for the scene's hold, so
the fingerprint's animation part changes exactly for gun units. A built-in not made yet
hashes with its key for rifle (plain text for pistol, as before). The gun prop keeps its
one shape: a rifle-length prop would change the shared part and re-render everything on
every switch (or need a second prop object, which re-renders everything once when added).
Consequences: Switching back and forth costs nothing once both holds' actions exist (old
stamps match again). Pistol actions and stamps from before are untouched. Make Built-in
Poses makes the chosen hold's set only. The rifle angles are tuned on the headless test
rig; how they land on real proportions is unchecked. A longer rifle prop is a separate
change.
