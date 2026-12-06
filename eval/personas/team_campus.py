# The team-contributor persona on campus-eats (candidate 02, a four-person group project): she owns the menu search, the notify
# package, their tests and the two handlers for them in ApiServer; she is honest about the parts her teammates wrote.
ANSWERS = {
    "p:campus-eats:bugfix.7da30d1ca6": {
        "team": "That was my change to the menu search. Searching for dosa did not find Masala Dosa because byName used contains on the exact text, so capital letters mattered. I noticed it when I tested with a lowercase word. I made the search lower case both the text and the item name, trimmed the text and return an empty list for empty text, and I wrote the first MenuSearchTest in the same commit.",
    },
    "p:campus-eats:bugfix.b76dd9c9f1": {
        "team": "Search results came in plain menu order, so searching coffee could show a cake before the coffee itself. I changed MenuSearch to also look at the category and to put the results in three buckets that are joined at the end: names that start with the text first, then names that contain it, then category matches, each keeping the menu order inside. The comment on byName says the name is old now.",
    },
    "p:campus-eats:constant.MAX_QUANTITY": {
        "team": "That is in OrderService, which Sharvari wrote, not me. As I understand it, MAX_QUANTITY stops a typing mistake like 200 instead of 2, the order is rejected with an IllegalArgumentException that the server turns into a 400. If it were much larger the check would not catch typos, and much smaller would block real group orders. I would have to ask her why exactly twenty.",
    },
    "p:campus-eats:error_path.ApiServer.java": {
        "team": "That is Thenmozhi's wrapper around every route in ApiServer. If a handler throws IllegalArgumentException, for example a bad quantity or a missing form field, the client gets a 400 with the message. Any other RuntimeException becomes a 500 server error with a general text, so no stack trace goes out. My search and notification handlers go through the same wrapper.",
    },
    "p:campus-eats:extend.integer_money": {
        "team": "Money is whole paise as ints everywhere. For three decimals and several currencies the Wallet and PaymentService, which Imtiaz wrote, would need an amount type with a currency and a scale instead of a plain int. MenuItem and OrderLine hold prices too, and in ApiServer the max filter in my handleMenuSearch multiplies the rupees by 100, so that part and the CSV loader would change. I would do it with a small Money class.",
    },
    "p:campus-eats:extend.locking": {
        "team": "Today InboxNotifier keeps the inboxes in memory maps and send is synchronized, which only works inside one process. With several processes the messages would have to move into shared storage such as a database table or a queue, with the unread count kept there. InboxNotifier would be replaced by another Notifier, which is why I made Notifier an interface, NotificationService would not change much, and Main would build the other implementation.",
    },
    "p:campus-eats:first_commits": {
        "team": "The first commit, the project setup with the gitignore, the README, build.sh and an empty Main, was made by Sharvari when our group started, I only joined in with my parts later. Then Thenmozhi added the MenuItem and the CSV menu loader so that everybody had a menu to work with. After that the orders and the payment came, and I built the menu search and the notifications on top of that.",
    },
    "p:campus-eats:how": {
        "team": "Main reads the port from the arguments, loads the menu from data/menu.csv with MenuRepository, and creates the services: the notification service with the InboxNotifier, the wallet and payment service, and the OrderService that uses the menu and payments and notifies the student. Then it creates the ApiServer with those and starts it. After that every request goes to ApiServer, which calls the right service. Thenmozhi wrote Main, but I use it daily to try my parts.",
    },
    "p:campus-eats:job_fit.1": {
        "team": "In my part the notify package: Notifier is an interface with a send method, InboxNotifier implements it with an inbox per student, and NotificationService decides which message to write when an order changes status and hands it to a Notifier. So the notification service does not know how the message is delivered, and I could change that without touching it. MenuSearch is a small class on its own too.",
    },
    "p:campus-eats:job_fit.2": {
        "team": "I did two endpoints in ApiServer: GET /menu/search with the optional q, veg, max and category parameters, and GET /notifications/{student}, which returns the inbox and marks it read. They use GET because they only read, and give 200 with a JSON body, and bad input becomes a 400 through the common wrapper. The other routes like creating and paying orders are my teammates' work.",
    },
    "p:campus-eats:mechanism.handleMenuSearch": {
        "team": "It parses the query string into a map. q is the text with an empty default, veg is true only if the parameter equals true, and max is read as an integer in rupees and multiplied by 100 to get paise, with zero meaning no limit. Then it calls MenuSearch.search with the text, the veg flag, the price limit and the category, turns every found item into JSON with itemJson, and sends the array with status 200.",
    },
    "p:campus-eats:mechanism.send": {
        "team": "send is synchronized because the HTTP server handles requests in several threads. It looks up the list of messages of the student, creates a new list in the inbox map if there is none, adds the message at the end so the oldest stays first, and raises that student's unread count by one. messagesFor later returns the list and the notifications endpoint marks it as read.",
    },
    "p:campus-eats:name_decision": {
        "team": "In my part I made Notifier an interface, so the NotificationService only calls send and does not care where the message goes. InboxNotifier is the in-memory version, and the methods are synchronized because requests come in different threads. For the whole project we also agreed in the group to keep money in paise as integers.",
    },
    "p:campus-eats:own_extend": {
        "team": "The server already handles requests in several threads, so shared state is the problem. In ApiServer I would check that the handlers do not keep fields that change, which my search handler does not. The real work is in the services behind it: OrderService with its map of orders and the next id counter, Sharvari's part, and the wallet balance, Imtiaz's part, need synchronization or a database. Main would just wire up the changed services.",
    },
    "p:campus-eats:own_parts": {
        "team": "It was a group project of four. I wrote the menu search with its tests, the notify package, that is Notifier, InboxNotifier and NotificationService, with their tests, the two handlers for search and notifications in ApiServer and a few lines in OrderService where it sends the notifications. Thenmozhi did the HTTP server, the JSON helper, the menu repository and the test runner, Sharvari did the orders and Imtiaz the wallet and payments. We used no outside libraries, only the JDK.",
    },
    "p:campus-eats:purpose": {
        "team": "Campus Eats is the backend of a canteen ordering system for our SE lab. A student looks at the menu, places an order, pays from a wallet and collects it when the canteen staff mark it ready, and gets a message in an inbox. It is plain Java with the JDK's HTTP server and the code is in packages: menu, order, payment, notify and http, plus a small test runner we wrote because JUnit was not allowed.",
    },
    "p:campus-eats:test_assert.testRankingOrder": {
        "team": "It puts a few coffee items in a repository, Filter Coffee and Cold Coffee in beverages and Coffee Cake in bakery, searches for coffee and checks the order of the results: names starting with the text first, then names that contain it, and the category matches after. It would catch someone breaking the ranking, for example going back to plain menu order or putting the category matches first.",
    },
    "p:campus-eats:test_assert.testReadyMessage": {
        "team": "It places an order for a student with an inbox notifier, sets the order to paid, and advances it to preparing and then to ready. Then it reads the student's messages and checks that there are three: placed, being prepared and ready, that the second says the order is being prepared with the order number, and that the last one contains the words is ready. It would catch the notification service skipping a status change or sending the messages in the wrong order or with the wrong text.",
    },
    "p:campus-eats:why.integer_money": {
        "team": "We keep money as whole paise in ints because floating point numbers cannot store amounts like 0.10 exactly, and the rounding errors add up in the wallet and in the order totals. With integers a balance is always exact. The trade-off is that you must remember to convert, rupees times 100 at the edge, like in my max filter, and only format with a decimal point when showing it.",
    },
    "p:campus-eats:why.locking": {
        "team": "The JDK server answers requests in several threads, and send changes the shared inbox map, the lists and the unread counts. Without synchronized two messages for the same student could be added at the same time and one could be lost or the count could be wrong. I used synchronized methods because it is simple for such a small class. The cost is that all senders wait for each other, which is fine for a canteen.",
    },
}
