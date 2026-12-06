ANSWERS = {
    "p:splitkar:bugfix.6cb692cbdd": {
        "fluent": "The csv could only describe expenses that everybody shares, but on the trip some things were shared by only a few of us, like the scooter fuel. I noticed that the balances were wrong for those. I added a fourth column, shared_by, with the names separated by semicolons, and an empty value still means everybody in the file. Expense got a sharedBy list for that, the reader parses the column, and I added a line with a partial split to the sample file.",
        "terse": "csv can only do expenses shared by everybody but some are only few people, like scooter fuel. balances were wrong. i add 4th column shared_by names with semicolon, empty is everybody. Expense get sharedBy list, reader parse it, sample file get new lines.",
    },
    "p:splitkar:bugfix.adbe7c653b": {
        "fluent": "When an amount did not divide evenly between the sharers the leftover paise were lost, so the balances did not add up to zero. I saw it when I added an expense of 250 rupees for three people on the sample and the total was off by one paisa. In Ledger I now sort a copy of the sharers by name, divide the amount, and give the leftover paise one each to the first people in that order, so it never depends on the order in the csv, and I added a test.",
        "terse": "when amount not divide evenly the leftover paise was lost, balances not zero. i see it with 250 rupees for 3 people, one paisa off. in Ledger now sort the sharers by name, divide, leftover paise one each to first persons. add a test.",
    },
    "p:splitkar:error_path.ExpenseReader.java": {
        "fluent": "That is when a line of the csv has fewer than three columns, so the payer, the amount or the description is missing. The reader throws an IllegalArgumentException that says which line number is bad and what is needed, and Main prints the message instead of a stack trace and stops, because a half read ledger would give wrong balances. A badly formatted amount fails in the same way when BigDecimal cannot read it.",
        "terse": "line of csv has less than 3 columns, payer or amount or description missing. reader throw IllegalArgumentException with the line number. Main print the message and stop, because half ledger give wrong balances. bad amount also fail with BigDecimal.",
    },
    "p:splitkar:first_commits": {
        "fluent": "I started with the smallest end to end version: an Expense class for one csv line, the reader, the Ledger that adds up the balances, a Main that prints them, and the Goa trip csv from our real trip as the sample, so I could check against the sheet. The next commit added the settle up part, the Settlement class, to say who pays whom. Then I did the shared_by column, the leftover paise fix and the tests.",
        "terse": "i start smallest version from csv to output: Expense for one line, reader, Ledger add up balances, Main print, and the goa trip csv as sample so i can check with the sheet. next commit settle up, Settlement class, who pay whom. then shared_by, leftover paise, tests.",
    },
    "p:splitkar:job_fit.0": {
        "fluent": "All of Splitkar is Java 17 without libraries: Expense, ExpenseReader, Ledger, Settlement and Main in src, with collections like List, TreeMap and Map for the balances, BigDecimal to read the amounts, exceptions for bad csv lines, and my own test class in the test folder.",
        "terse": "all of it is java 17 no library. classes Expense, ExpenseReader, Ledger, Settlement, Main. List, TreeMap, Map for balances, BigDecimal for amount, exceptions for bad line, own LedgerTest.",
    },
    "p:splitkar:job_fit.1": {
        "fluent": "I split the problem in classes with one job each: Expense holds one line of the csv, ExpenseReader turns csv text into Expense objects and rejects bad lines, Ledger works out the balance of every person, and Settlement turns balances into payments. Main only connects them. That way I could test the Ledger without any file reading.",
        "terse": "classes one job each: Expense is one csv line, ExpenseReader make Expense objects and reject bad lines, Ledger compute balance of each person, Settlement make the payments. Main only connect them. so i test Ledger without files.",
    },
    "p:splitkar:mechanism.Expense": {
        "fluent": "Expense is the object for one line of the csv. It keeps the payer, the amount as an int number of paise, the description and a list sharedBy of the names that share the expense, where an empty list means everybody in the file. The constructor just stores them, and there are getters for the Ledger to read. It has no logic, the splitting happens in Ledger.",
        "terse": "Expense is one csv line. fields: payer, amountPaise int, description, sharedBy list of names, empty list mean everybody. constructor only store them, getters for Ledger. no logic, splitting is in Ledger.",
    },
    "p:splitkar:name_decision": {
        "fluent": "I keep every amount as an int number of paise and never use double. The reader converts the rupee text with BigDecimal, and the balances always add up to exactly zero, even when a bill does not divide evenly, because the leftover paise are handed out one each in name order.",
        "terse": "all amount are int paise, no double. reader convert the rupee text with BigDecimal. balances always zero because leftover paise given one each in name order.",
    },
    "p:splitkar:own_parts": {
        "fluent": "I wrote all of it myself on my own after our Goa trip: the five classes, the sample csv from the real trip and the LedgerTest. There are no libraries, only the JDK. The greedy settle up idea, that the one who owes most pays the one owed most, is something I know from a data structures class and it is explained in the README.",
        "terse": "i write all myself after goa trip: the classes, sample csv from real trip, LedgerTest. no library only JDK. the greedy settle idea i know from data structures class, its in README.",
    },
    "p:splitkar:purpose": {
        "fluent": "Splitkar is a small command line tool for splitting trip expenses. You give it a csv of who paid what and for whom, and it prints how much each person is up or down and the payments that settle everything. The parts are Expense for one line, ExpenseReader for the csv, Ledger for the balances, Settlement for who pays whom, and Main.",
        "terse": "command line tool split trip expenses. give csv who paid what, it print balance of each person and payments to settle. parts: Expense, ExpenseReader, Ledger, Settlement, Main.",
    },
    "p:splitkar:test_assert.testLeftoverPaise": {
        "fluent": "It builds one expense of 250 rupees paid by C and shared by A, B and C, and asks the Ledger for the balances. 25000 paise divided by three is 8333 with one paisa left, so it checks that A, first in name order, pays 8334 and the others 8333, and that everything adds up to zero. It would catch a change that loses the leftover paisa or hands it out in csv order instead of name order.",
        "terse": "one expense 250 paid by C shared A B C, get balances. 25000/3 is 8333 and 1 left, so check A is first by name and pays 8334, others 8333, total zero. it catch if leftover paisa lost or given by csv order.",
    },
    "p:splitkar:why.integer_money": {
        "fluent": "With double, amounts like 0.10 cannot be stored exactly and after many additions and divisions the balances are off by tiny fractions, so they never add up to exactly zero and the settle up could leave a few paise unpaid. With whole paise in an int everything is exact. The cost is that I have to convert at the edges, the reader moves the decimal point of the rupee text by two places, and I have to decide who gets the leftover paise when a bill is not divisible.",
        "terse": "double cannot keep 0.10 exact so after many add and divide balances off by small bit and not zero, settle up leave few paise. int paise is exact. cost: convert at edge, reader move decimal point 2 places, and decide who get leftover paise.",
    },
}
