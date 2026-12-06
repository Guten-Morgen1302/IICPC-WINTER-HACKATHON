ANSWERS = {
    "p:roomsplit:error_path.cli.py": {
        "fluent": "That is around adding an expense. to_paise can raise ValueError when the amount is not a valid number, or has more than two decimals, and add_expense can raise it for a payer who is not a member of the room or an empty list of people to split with. Instead of a stack trace the command prints error and the message and exits with a failure code, and because the save is after that block nothing is written to room.json for a bad expense.",
        "terse": "around adding expense. to_paise can raise ValueError if amount not a number or more than two decimals, add_expense if payer not member or empty among list. print error and message and exit, no stack trace. save is after so nothing written to room.json.",
    },
    "p:roomsplit:extend.integer_money": {
        "fluent": "The money module is where amounts are converted, to_paise from text and rupees back to text for printing, so that is where a third decimal place or a currency has to be handled, for example a Money value with an amount and a currency and a scale. The ledger stores integers in room.json, so the file format needs a currency field and a migration of old files, settle has to refuse to mix currencies, and cli.py only passes the text through and prints. The tests for money and settle would change.",
        "terse": "money module do the convert, to_paise from text and rupees back to text, so there handle third decimal and currency, maybe Money with amount, currency, scale. ledger store ints in room.json so file need currency field and migrate old files, settle must not mix currency, cli only pass text and print. tests change.",
    },
    "p:roomsplit:job_fit.0": {
        "fluent": "All of roomsplit is Python with only the standard library, in several files: cli with argparse, ledger for loading and saving the json file and adding expenses, money for the paise conversion, and settle for balances and settling. I used functions with one job each, json for the data file, and exceptions for bad input.",
        "terse": "all roomsplit is python standard library only, several files: cli with argparse, ledger load and save the json and add expenses, money for paise convert, settle for balances and settling. functions with one job, json data file, exceptions for bad input.",
    },
    "p:roomsplit:job_fit.3": {
        "fluent": "There are tests for every part in the tests folder with unittest: test_money for the conversions, test_ledger for adding expenses and the uneven split, test_settle for balances and payments, and test_cli which runs the real main with a temporary file. Some of them use random data with a fixed seed, for example one that makes fifty random rooms and checks that the settle payments clear every balance.",
        "terse": "tests for every part in tests folder with unittest: test_money for convert, test_ledger for add expense and uneven split, test_settle balances and payments, test_cli run real main with temp file. some use random data with fixed seed, like fifty random rooms and check payments clear every balance.",
    },
    "p:roomsplit:mechanism.cmd_add": {
        "fluent": "cmd_add loads the room data from the json file. If the command has --among it splits that text at the commas into a list of names, otherwise among is None, which means everybody in the room. Then inside a try it converts the amount text to paise with to_paise and calls add_expense with the payer, the paise, the description and the names. A ValueError exits with an error message. If it worked it saves the data back to the file and prints a line saying who paid how much for what.",
        "terse": "load room data from json file. if --among split text at commas to list of names, else None meaning everybody. in try: to_paise on amount text, then add_expense with payer, paise, what, names. ValueError exit with error message. if ok save data to file and print who paid how much for what.",
    },
    "p:roomsplit:name_decision": {
        "fluent": "All the amounts are whole paise in ints and never floats. Another decision is how the leftover paise are shared: they go round the room, starting at the first name for the first expense and at the second name for the second one, so it is not always the same roommate who pays the extra paisa. And settle goes through people in name order so the list looks the same every week.",
        "terse": "all amount are whole paise ints, never floats. leftover paise go round the room, first expense start at first name, second at second name, so not same roommate always pay extra. settle go in name order so list same every week.",
    },
    "p:roomsplit:own_extend": {
        "fluent": "Right now cmd_add loads the whole json file, changes it and saves it again, so two users at the same moment could overwrite each other, the later save wins and the first expense is lost. I would put a lock file around the load, change and save in cli.py, or write to a temporary file and rename it, and read again just before saving. The ledger module that does the file reading and writing is the other part affected, and the tests in test_cli need a case with two processes. The money and settle modules would not change.",
        "terse": "now cmd_add load whole json, change, save again, so two users same time can overwrite, later save win and first expense lost. i add lock file around load change save in cli.py, or write temp file and rename, and read again before save. ledger module also change, test_cli need two process case. money and settle no change.",
    },
    "p:roomsplit:own_parts": {
        "fluent": "I wrote all of it myself for our room: the cli, the ledger, money, settle and all the tests, and the example file room214.json. It uses only the standard library, argparse and json. The idea of letting the extra paise go round the room is my own, because the first version always gave it to the same person and my roommates complained.",
        "terse": "i write all myself for our room: cli, ledger, money, settle, tests and the example room214.json. only standard library argparse and json. the extra paise go round idea is mine, first version always same person and roommates complain.",
    },
    "p:roomsplit:purpose": {
        "fluent": "Roomsplit keeps track of who paid for what in our room and who owes whom. You add expenses from the command line, optionally shared by only some people, list them, see the balances and run settle to get the payments that clear everybody. The data is in a json file. The parts are cli, ledger for the file and expenses, money for paise conversion, and settle for balances and payments.",
        "terse": "keep track who paid for what in our room and who owe whom. add expenses from command line, maybe shared by some people only, list, balances, settle to get payments. data in json file. parts: cli, ledger, money, settle.",
    },
    "p:roomsplit:test_assert.test_payments_clear_": {
        "fluent": "It makes fifty random rooms with a fixed seed, two to eight people and twelve random expenses each, computes the balances, runs settle, and checks that after applying all the payments every balance is exactly zero. It catches mistakes in the settle logic, like a payment that is one paisa wrong, a person skipped, or the loop ending too early, that a few hand-written examples could miss. The fixed seed keeps the test repeatable.",
        "terse": "make fifty random rooms with fixed seed, 2 to 8 people and 12 expenses, compute balances, run settle, check after all payments every balance exactly zero. catch mistakes in settle like payment one paisa wrong, person skipped, loop end too early, that few hand examples miss. fixed seed so repeatable.",
    },
    "p:roomsplit:why.integer_money": {
        "fluent": "With floats a sum like 113.33 plus 126.67 plus 13.33 can come out one paisa off, and over many expenses the balances stop adding up to zero, so settle would leave somebody owing a tiny amount. With whole paise in ints the arithmetic is exact. The price is that I have to convert at the edges, to_paise when reading the text and rupees when printing, and decide who pays the leftover paisa when an amount does not divide evenly.",
        "terse": "with floats 113.33 + 126.67 + 13.33 can be one paisa off and over many expenses balances not zero, settle leave somebody owing tiny bit. whole paise ints exact. price: convert at the edges, to_paise reading and rupees printing, and decide who pay leftover paisa.",
    },
}
