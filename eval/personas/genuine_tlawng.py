ANSWERS = {
    "p:tlawng-raft:bugfix.66e8189d20": {
        "fluent": "The world moved once per screen refresh, with speeds in pixels per frame. I noticed it when I tried the game on a friend's 144 Hz monitor and it ran more than twice as fast as on my laptop. I changed all the speeds in config.js to pixels per second, added STEP as one sixtieth of a second, and made the loop in main.js run the world in fixed steps from the time that passed instead of once per frame.",
        "terse": "world move one time per screen refresh, speed was pixels per frame. i see it on friend monitor 144hz, game very fast. i change config.js speeds to per second, add STEP 1/60, and main.js loop do fixed steps from elapsed time.",
    },
    "p:tlawng-raft:bugfix.83492d8104": {
        "fluent": "Every lantern made the river a bit faster, so a player who collected lanterns got a faster river and a player who missed them stayed slow, which was unfair and made the speed hard to reason about. I saw it while tuning the difficulty with the bot. I removed SPEED_PER_LANTERN and made the speed depend on distance, with a start speed, a gain per thousand pixels and a maximum, so it is the same for everybody.",
        "terse": "each lantern make river faster, so who take lantern got faster river, not fair and hard to tune. i see it when tuning with bot. i remove SPEED_PER_LANTERN, now speed depend on distance, with start speed, gain per 1000 pixels and a max.",
    },
    "p:tlawng-raft:constant.RIPPLE_GAP": {
        "fluent": "RIPPLE_GAP is the distance in pixels between two lines of ripples on the water, which render.js shifts with the distance so the river seems to move. I chose 70 by trying it, it looks like moving water without being busy. A much smaller value would draw lots of lines, cost drawing time and look noisy, and a much larger one would leave empty water and the movement would be hard to see.",
        "terse": "RIPPLE_GAP is pixels between two lines of ripples on the water, render.js move them with the distance. 70 look ok when i try. too small many lines and noisy, too big water empty and no feeling of move.",
    },
    "p:tlawng-raft:error_path.storage.js": {
        "fluent": "That catch is around localStorage. It can throw when the browser blocks storage, for example in private mode, or when the stored value is damaged. In that case loadBest just returns zero so the game still starts, the best score simply is not remembered, and nothing crashes.",
        "terse": "localStorage can throw, private mode or browser block it, or the value broken. then loadBest return 0 so game still start, only best score not saved. no crash.",
    },
    "p:tlawng-raft:extend.fixed_timestep": {
        "fluent": "The fixed step already makes the game speed the same on a 144 Hz screen, because the loop runs STEP sized updates from the time passed, so mostly nothing changes in world.js. On a slow phone the risk is falling behind, so MAX_FRAME in config.js caps how much time one frame may catch up. I would look at main.js to maybe interpolate the drawing between two steps so 144 Hz looks smooth, and render.js would then need the previous positions. config.js, main.js and render.js are the affected parts.",
        "terse": "fixed step already keep same speed on 144hz. slow phone fall behind so MAX_FRAME in config.js cap the catch up. i change main.js to interpolate drawing between steps, render.js need old positions. world.js no change.",
    },
    "p:tlawng-raft:extend.seeded_rng": {
        "fluent": "The seed already decides the whole river, because createWorld takes a seed and gives it to makeRng in rng.js, and the address can carry ?seed=4821. For a short shareable code I would only change main.js to read and show the code, maybe turning the number into a few letters, and the game over screen in render.js to display it. rng.js, spawner.js and world.js stay as they are since the same seed gives the same river.",
        "terse": "seed already decide the river, createWorld take seed and give to makeRng in rng.js, address has ?seed=. for short code i change main.js read and show the code, maybe letters, and render.js show it at game over. rng, spawner, world no change.",
    },
    "p:tlawng-raft:first_commits": {
        "fluent": "I started with the smallest thing that shows something moving: an index.html with a canvas, a style.css, one game.js where the raft moves left and right, and a short README. Then the next commit made rocks float down the river in the same game.js. Only later I split everything into the ES modules, config, rng, collide, spawner, world, input, render and main, once the single file got hard to read.",
        "terse": "i start with smallest thing that move: index.html with canvas, style.css, one game.js raft left and right, short README. next commit rocks come down the river, same game.js. later i split to modules config, rng, collide, spawner, world, input, render, main.",
    },
    "p:tlawng-raft:how": {
        "fluent": "main.js starts by taking the canvas and its context, then it creates the input, creates the world from the seed and loads the best score from storage.js. The loop runs on requestAnimationFrame: it adds the time that passed, capped by MAX_FRAME, and while enough time is stored it calls stepWorld from world.js with the fixed STEP and the keys from input.js. After that render.js draws the water, rocks, lanterns and the raft. When the game ends it saves the best score with storage.js and waits for restart, and pause just stops the stepping.",
        "terse": "main.js get canvas and context, make input, make the world from seed, load best score from storage. loop with requestAnimationFrame: add elapsed time (cap MAX_FRAME), while enough time call stepWorld in world.js with STEP and keys from input. then render.js draw. when game over save best in storage, wait restart. pause stop the stepping.",
    },
    "p:tlawng-raft:mechanism.makeRng": {
        "fluent": "makeRng takes a seed and keeps one number, state, forced to an unsigned 32 bit integer. Each call to next multiplies state by 1664525 with Math.imul so it stays in 32 bits, adds 1013904223, wraps it with the unsigned shift, and returns state divided by 2 to the 32 as a float from zero up to one. range then maps that to a number between lo and hi. It is a linear congruential generator, and the same seed always gives the same sequence.",
        "terse": "makeRng take seed and keep one number state as unsigned 32 bit. next: Math.imul(1664525, state) + 1013904223, then >>> 0, return state / 2^32 float 0 to 1. range map it between lo and hi. its LCG, same seed same numbers.",
    },
    "p:tlawng-raft:name_decision": {
        "fluent": "The biggest one is that all randomness comes from one seeded generator in rng.js and the world moves in fixed time steps, so a river can be replayed exactly from its number. The rules in world.js do not touch the canvas, which also lets the tests and the bot run in plain Node.",
        "terse": "all random come from one seeded generator in rng.js and world move in fixed steps, so river can be replayed from number. rules in world.js not touch canvas so tests and bot run in node.",
    },
    "p:tlawng-raft:own_extend": {
        "fluent": "render.js only draws what the world says, so it would barely change. The real work is keeping the state: I would save the world, the seed, the distance, the score and the lives, to localStorage regularly and on the page hiding, and load it in main.js on start. storage.js would get the new save and load functions, main.js the restore, and world.js would need a way to be created from saved data. Pausing already exists, so it would be pause plus restore.",
        "terse": "render.js only draw so almost no change. the work is saving state: seed, distance, score, lives to localStorage often and when page hide, load it in main.js at start. storage.js new save/load, main.js restore, world.js create from saved data.",
    },
    "p:tlawng-raft:own_parts": {
        "fluent": "I wrote all the game code myself: config, rng, collide, spawner, world, input, render, storage and main, plus the tests and the bot. There is no library. The random number formula is the common linear congruential one that I took from the table on the Wikipedia page, and I mention that in the comment. Everything else came from my own work and the browser documentation.",
        "terse": "i write all the game code myself, config, rng, collide, spawner, world, input, render, storage, main, tests and the bot. no library. only the LCG numbers i take from wikipedia table, written in the comment.",
    },
    "p:tlawng-raft:purpose": {
        "fluent": "Tlawng Raft is a small browser game in plain JavaScript on one canvas. You steer a bamboo raft down the river, avoid rocks and logs and pick up lanterns for points, and the river gets faster the further you go. The code is split into modules: config for the numbers, rng for seeded randomness, collide for overlap checks, spawner for the rows of rocks, world for the rules, input, render for drawing, storage for the best score and main for the loop.",
        "terse": "small browser game plain javascript, one canvas. steer raft down river, avoid rocks and logs, take lanterns for points, river faster with distance. modules: config, rng, collide, spawner, world, input, render, storage, main.",
    },
    "p:tlawng-raft:test_assert.picking up a lantern": {
        "fluent": "The test creates a world, remembers the river speed, puts a lantern right next to the raft and steps the world once. Then it checks that the score went up by the lantern points and that the river speed is the same as before. It protects the change where speed depends on distance and not on lanterns, so if someone brings back a speed gain per lantern the test fails.",
        "terse": "make world, save river speed, put lantern near raft, step once. check score go up by lantern points and speed same as before. it protect that speed depend on distance not lantern. if speed per lantern come back test fail.",
    },
    "p:tlawng-raft:why.fixed_timestep": {
        "fluent": "Before, the world moved once per screen refresh, so on a 144 Hz monitor the game ran more than twice as fast. With a fixed STEP of one sixtieth of a second the rules always see the same time step whatever the screen does, so speed is the same everywhere, collisions are predictable and the same seed replays the same river in the tests and the bot. The trade-off is a bit more code in the loop, an accumulator, a cap with MAX_FRAME, and the drawing may be a little behind the last step.",
        "terse": "before world move once per refresh so 144hz was too fast. with fixed STEP 1/60 the rules always same time step so speed same everywhere, collision predictable, same seed same river in tests. trade-off: more code in loop, accumulator, MAX_FRAME cap, drawing little behind.",
    },
    "p:tlawng-raft:why.seeded_rng": {
        "fluent": "I wanted a river to be replayable from a number, for sharing, for debugging a hit that looked wrong, and for the tests and the bot to get the same rocks every run. Math.random cannot be started from a seed, so I wrote a small generator in rng.js. The trade-off is that a simple linear congruential generator is not high quality and not secure, which does not matter for rocks, and I have to pass the generator around instead of just calling Math.random.",
        "terse": "i want river replay from a number, for sharing, debug and so tests and bot get same rocks. Math.random cant take a seed so i write small generator in rng.js. trade-off: simple LCG not high quality, ok for rocks, and i must pass the generator around.",
    },
}
