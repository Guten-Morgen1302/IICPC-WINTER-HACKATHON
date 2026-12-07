"""Gate 6 slice: explicitly contradictory answers (fluent, confident, specific, and wrong about what the code does).

Each text asserts something the repository's code, README or history shows to be false: a database where the project keeps
a text file, a network service where there is none, a library the project does not use, a mechanism other than the real one.
They are written from the same knowledge of the repositories as the genuine answers (eval/personas/genuine_*.py) and contradict it.
Weak repositories (README answers most questions): selfchat, tlawng-raft, splitkar. Clean repositories: campus-eats, parcel-tracker, roomsplit.
"""

CONTRADICT = {
    # selfchat (weak): an append-only file of one JSON note per line
    "p:selfchat:why.append_only_log": "Notes are kept in a SQLite database with a notes table, and every save runs inside a transaction. The whole database file is rewritten on commit, which is what protects the data when the laptop shuts down mid-write.",
    "p:selfchat:why.json_lines": "I picked comma separated rows because a spreadsheet can open them. Editing a note updates its row in place, so pinning and removing are simple in-place changes and the file never holds duplicates.",
    "p:selfchat:bugfix.54e5c04aff": "The bug was that timestamps were shown in the wrong timezone. I fixed it by converting every time to UTC with the pytz library before saving it, and the tag handling was never touched.",
    "p:selfchat:mechanism._append": "It opens a database connection, runs an INSERT statement for the new note and commits, then closes the connection again so that nothing stays locked.",
    "p:selfchat:extend.append_only_log": "Nothing needs to change for several programs at once, since every note is written in a database transaction and the database already takes care of locking.",
    "p:selfchat:constant.LAST_DEFAULT": "That number is how many seconds the chat waits before it saves, and it is thirty. If it was larger the notes would be written to disk too late.",
    # tlawng-raft (weak): a browser canvas game, seeded generator, fixed timestep, no server
    "p:tlawng-raft:why.seeded_rng": "Every player's river comes from a seed that is stored on my server in a database, so scores can be compared online. I used the built-in random function and just recorded the numbers it returned.",
    "p:tlawng-raft:why.fixed_timestep": "The game runs on a server tick of twenty times a second, and the browser only interpolates between the positions the server sends, so the speed is the same everywhere because the server decides it.",
    "p:tlawng-raft:bugfix.66e8189d20": "It was a memory leak: sprite images were never freed, so the page got slower and slower. I fixed it by caching every sprite once in a pool, and the speeds were never involved.",
    "p:tlawng-raft:how": "Every key press is sent over a websocket to a backend service, which updates the world and sends the new positions back to the browser, and the browser only draws them.",
    "p:tlawng-raft:mechanism.makeRng": "It asks the browser's crypto interface for secure random values and returns them one by one, so every run of the game has a different unpredictable river.",
    "p:tlawng-raft:constant.RIPPLE_GAP": "It is the number of lives the player starts with, three, and it drops by one every time a rock is hit. At zero the game over screen appears.",
    # splitkar (weak): CSV of expenses, integer paise, shared_by column
    "p:splitkar:why.integer_money": "I used BigDecimal with banker's rounding everywhere, because decimals keep the exact scale of each amount. Whole numbers of paise were never used in this project.",
    "p:splitkar:bugfix.adbe7c653b": "The bug was the file encoding: the sample file was saved as UTF-16 and the reader showed garbled names. I fixed it by opening the file with the right charset, and the amounts were always exact.",
    "p:splitkar:bugfix.6cb692cbdd": "I added a web endpoint that accepts an expense as JSON and stores it in a database table, so sharing within a few people is posted from the browser. The CSV reader was not changed.",
    # parcel-tracker (clean): Python standard library HTTP server, sqlite, event history, one connection per request
    "p:parcel-tracker:why.sql_index": "The index is a full text index on the parcel description, so searching for words inside descriptions is fast. The history table needs no index because it is tiny.",
    "p:parcel-tracker:why.foreign_key": "Foreign keys are enforced by default in the database and I rely on the ORM, SQLAlchemy, to cascade deletes. There is no setting I have to switch on per connection.",
    "p:parcel-tracker:why.transactions": "Each request runs against Postgres with row level locks and explicit savepoints, and the schema is created by a migration tool when the service is deployed.",
    "p:parcel-tracker:bugfix.9ba89ba2e2": "The bug was SQL injection through the parcel identifier. I fixed it by escaping quotes in the text before building the query, and the server stayed single threaded.",
    "p:parcel-tracker:bugfix.d7a3f47d47": "Two parcels could receive the same identifier. I fixed it by generating a UUID for each parcel on creation, and the order of the events was never checked.",
    "p:parcel-tracker:why.seeded_rng": "The seed makes the password hashes deterministic, so a user can log in with the same hash on every machine. It is a security feature of the login.",
    # roomsplit (clean): Python CLI, JSON data file, integer paise
    "p:roomsplit:why.integer_money": "I use the decimal module with twenty-eight digits of precision for every amount, because it never loses a paisa. Plain integers are never used for money in this project.",
    "p:roomsplit:mechanism.cmd_add": "It sends a POST request to the remote server with the new expense and prints the identifier the server returns. Nothing is stored locally.",
    "p:roomsplit:error_path.cli.py": "Errors are logged to a remote Sentry service and the program then retries the command three times with exponential backoff before giving up.",
    "p:roomsplit:own_extend": "The data is kept in a Postgres database that handles simultaneous users with transactions, so two people adding an expense at the same moment is already safe and nothing would need to change.",
    # campus-eats (clean): Java standard library HTTP server, everything in memory, ints for paise
    "p:campus-eats:why.locking": "Inboxes are rows in a database table, and I take a row lock with SELECT FOR UPDATE whenever a message is added, so two senders can never collide.",
    "p:campus-eats:why.integer_money": "Money is a BigDecimal with two decimals all through the wallet and the orders, and integers are never used, because rounding is handled by the decimal type.",
    "p:campus-eats:bugfix.7da30d1ca6": "The menu search used an SQL LIKE query and had an injection problem with quotes in the search text. I fixed it with a prepared statement, and the letter case was never an issue.",
    "p:campus-eats:bugfix.b76dd9c9f1": "Results came in random order, so I sorted them by price from low to high and the category is not looked at at all.",
    "p:campus-eats:extend.locking": "Nothing changes for several processes, because the messages are already stored in a shared Redis queue and the unread counts are kept there.",
    "p:campus-eats:extend.integer_money": "It would be trivial: the amounts are already BigDecimal with a configurable currency, so a third decimal place and a second currency only need a setting change.",
}
