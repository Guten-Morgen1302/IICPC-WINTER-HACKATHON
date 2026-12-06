ANSWERS = {
    "p:selfchat:bugfix.54e5c04aff": {
        "fluent": "Tags were case sensitive, so #Lab and #lab were two different tags in the tag list and when I filtered the log. I noticed it when I filtered by a tag I had typed with a capital letter and half of my notes were missing. I changed find_tags in message.py to lowercase every tag and keep each tag only once, in the order it appears, and the store's with_tag lookup had to follow.",
        "terse": "tag #Lab and #lab was different tags. i see it when log by tag, some notes missing. i fix find_tags in message.py, make lowercase and no double, with_tag in store also.",
    },
    "p:selfchat:constant.LAST_DEFAULT": {
        "fluent": "LAST_DEFAULT is how many notes the /last command in chat mode shows when you type it without a number. I picked five because it fits in the small terminal tab I keep open and it is enough to see what I wrote just now. If it were much larger, /last would push everything else off the screen, and if it were one it would be no better than looking at the last line.",
        "terse": "its how many notes /last show when no number. five because fit in my small terminal tab. too big the screen full and scroll, too small like one not useful.",
    },
    "p:selfchat:error_path.store.py": {
        "fluent": "That except is around json.loads when reading a line of the notes file. It fails when a save was cut off, for example the laptop switched off while writing, so the last line is only half a JSON object. Instead of crashing, it prints a warning to stderr with the line number and skips that line, so all the other notes still load.",
        "terse": "json.loads fail on one line, when save was cut in half like laptop off. dont crash, print warning with line number to stderr and skip that line, other notes ok.",
    },
    "p:selfchat:extend.append_only_log": {
        "fluent": "Appending a short line is mostly safe, but my _append first checks whether the file ends without a newline and then writes, and that is two steps. With two programs those steps could interleave and glue lines together. I would take a file lock around the check and the write in store.py, or write each line with a single os.write on a file opened with O_APPEND. cli.py and repl.py only call store.add so they would not change, but I would add a test that starts two processes.",
        "terse": "two program write same time can mix the lines. i change store.py _append, lock the file (flock) around check newline and write. cli and repl only call store.add so no change. add test with two process.",
    },
    "p:selfchat:job_fit.1": {
        "fluent": "The whole tool is Python using only the standard library: argparse in cli.py, json and os in store.py, re in message.py and search.py, and unittest for the tests in the tests folder. It reads and writes a data file, which is the kind of script the job describes.",
        "terse": "all of it is python, only standard library. store.py read and write the json lines file. tests with unittest in tests folder.",
    },
    "p:selfchat:mechanism._append": {
        "fluent": "_append first calls _ends_in_the_middle_of_a_line, which opens the file in binary mode, seeks to the last byte and checks if it is a newline. If a save was cut off the file does not end with a newline, so start becomes a newline to finish the broken line. Then it opens the file in append mode and writes start plus the entry as JSON, with ensure_ascii off, and a newline. So a broken line never gets glued to the new note.",
        "terse": "first check if file end without newline (_ends_in_the_middle_of_a_line, seek to last byte). if yes start is a newline. then open append mode, write start + json.dumps(entry) + newline. so new note not stuck to the broken line.",
    },
    "p:selfchat:mechanism.demo": {
        "fluent": "demo makes a temporary folder, creates a Store on a demo.jsonl inside it and adds the sample NOTES with fixed times. Then it runs the real cli main for a series of commands: log --exact, find assign fri, log ds, pin 2, rm 3, say one more note, log and tags. It shows everything without touching your own notes file, and the folder is deleted at the end.",
        "terse": "make temp folder, Store with demo.jsonl, add the NOTES with fixed time. then run commands with cli main: log, find, pin, rm, say, tags. temp folder is deleted after so my real notes safe.",
    },
    "p:selfchat:name_decision": {
        "fluent": "The main one is that the notes file is an append-only log, one JSON object per line, and even rm and pin are lines added at the end instead of editing the file. all() replays the lines from the top in order. I made it that way after my first version, one big JSON list, got corrupted when a save was cut off.",
        "terse": "notes file only add line at end, one json per line. rm and pin are also new lines. all() read from top and apply every line. because old version one big json broke.",
    },
    "p:selfchat:own_extend": {
        "fluent": "store.all() reads and replays the whole file every time, and find scores every note, so with a hundred times more notes every command would get slow. I would change store.py to keep an index or a cached copy of the replayed notes, or move to sqlite, and compact the log now and then. search.py would have to use that index instead of looping over all messages, and cli.py and repl.py would change only a little if the store interface stays the same.",
        "terse": "store.all read whole file every command and search go through all notes. 100 times more is slow. i change store.py, keep index or cache, maybe sqlite. search.py also change. cli and repl only little.",
    },
    "p:selfchat:own_parts": {
        "fluent": "I wrote all of it myself: message.py, store.py, search.py, export.py, cli.py, repl.py, the tests and demo.py. It uses only the standard library, argparse, json, re and unittest, so nothing came from a package. The chat mode idea is from messaging apps and I only read the Python docs.",
        "terse": "i write all myself, message, store, search, export, cli, repl, and tests. only python standard library, no package. i read python docs only.",
    },
    "p:selfchat:purpose": {
        "fluent": "selfchat is a notes tool for the terminal, like chatting with yourself. You type a line and it is saved with the time, words starting with # are tags, and later you can log, find by words, pin, remove or export to markdown. It also has a chat mode. The code is split into message.py for one note and tags, store.py for the file, search.py for find, repl.py for chat mode, export.py for markdown and cli.py for the commands.",
        "terse": "terminal notes tool, you type a line it save with time, tags with #. log, find, pin, rm, export markdown, and chat mode. files: message, store, search, repl, export, cli.",
    },
    "p:selfchat:test_assert.test_nothing_is_ever": {
        "fluent": "It removes note 1 and then reads the file's lines and checks that the old lines are all still there and the file only grew. It guards the append-only design: if somebody changes remove to rewrite the file, this test fails, and then a cut-off save could destroy old notes again.",
        "terse": "remove note 1 then read file, check the old lines still there and only one line added. it protect the append only. if remove rewrite the file the test fail.",
    },
    "p:selfchat:why.append_only_log": {
        "fluent": "My first version kept one big JSON list and rewrote the whole file for every note. When my laptop switched off during a save the file was cut off and json.load could not read any of it, so I lost all my notes. With one line per note a crash can only break the last line, which all() skips with a warning, and I do not have to read and write everything on each save. The cost is that the file never shrinks, and removing a note is just another line.",
        "terse": "first version one big json list, write whole file every time. laptop off in the middle of save, file cut, json.load fail, all notes lost. now only add line at end, crash break only last line and it is skipped. cost: file only grow.",
    },
    "p:selfchat:why.json_lines": {
        "fluent": "One object per line makes every note independent, so a broken line does not stop the others loading, I can append with a plain write, and I can read the file in an editor or with grep. The trade-off is that I cannot edit a note in place, so pin and remove are extra lines that I replay, and reading means going through the whole file.",
        "terse": "each note own line so broken line not break the others, can append easy, can read with editor. trade-off: cant change in place, pin and rm are more lines, must read whole file.",
    },
}
