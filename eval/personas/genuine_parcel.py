ANSWERS = {
    "p:parcel-tracker:bugfix.9ba89ba2e2": {
        "fluent": "With the plain HTTPServer one client that connected and then sent nothing blocked every other request, because it handles one request at a time. I noticed it in the api tests when a test that opened a connection and never sent a body made the next test hang. I changed ParcelServer to ThreadingHTTPServer so every request gets its own thread, and since sqlite connections cannot be shared between threads I kept one connection per request in connect.",
        "terse": "plain HTTPServer do one request at a time, so one client who connect and send nothing block everybody. i see it in api test, one test hang the next. i change ParcelServer to ThreadingHTTPServer, one thread per request. sqlite connection not shared so one connection per request.",
    },
    "p:parcel-tracker:bugfix.d7a3f47d47": {
        "fluent": "An event could be added with an occurred_at time that was older than the latest event of the parcel, so the history showed delivered before picked up and the current status was wrong when sorted by time. I found it when I tried adding an event with a time from yesterday. In add_event in store.py I now compare the new time with the time of the latest event and raise a TransitionError if it is older. All times are UTC in one fixed format, so comparing the strings works.",
        "terse": "event can have occurred_at older than the latest event, so history show delivered before picked up and status wrong. i see it when add event with yesterday time. in add_event store.py compare new time with latest event, raise TransitionError if older. all times UTC same format so string compare ok.",
    },
    "p:parcel-tracker:constant.DEFAULT_LIMIT": {
        "fluent": "DEFAULT_LIMIT is how many parcels the list endpoint returns when the client sends no limit, and MAX_LIMIT is the cap of one hundred. Twenty fits on one screen of a client and keeps the query and the answer small. If it were much larger, one call could return a huge list and be slow, and if it were very small a client would need many requests to see the parcels. The server rejects a limit below one.",
        "terse": "DEFAULT_LIMIT is how many parcels list return if client send no limit, MAX_LIMIT 100 is the cap. 20 is one screen and small answer. too big one call slow and huge, too small client need many requests. limit below 1 is rejected.",
    },
    "p:parcel-tracker:error_path.server.py": {
        "fluent": "That is reading the Content-Length header of a POST. A client can send something that is not a number, like abc, and int fails with ValueError. A negative number is wrong in the same way. In both cases the server raises BadRequest with the message that Content-Length must be a number, so the client gets a 400 with a JSON error, and the handler never tries to read that body.",
        "terse": "reading Content-Length header of POST. client can send not number like abc, int fail ValueError. negative also wrong. both case raise BadRequest, client get 400 with json error, handler not read the body.",
    },
    "p:parcel-tracker:first_commits": {
        "fluent": "The first commit was only a gitignore and a short README with what I wanted to build. Then I started with the database, because everything depends on the data: schema.sql with the parcels and events tables, and a small db.py helper to connect and create the tables. After that came the store with the queries and status rules, the tracking codes, validation and only then the http server and router on top.",
        "terse": "first commit only gitignore and short README what i want build. then database, because all depend on data: schema.sql parcels and events tables, small db.py to connect and create tables. then store with queries and status rules, tracking codes, validation, and last http server and router.",
    },
    "p:parcel-tracker:job_fit.1": {
        "fluent": "The whole project is a REST API: POST /parcels creates a parcel and returns the tracking code with 201, GET /parcels/{code} returns it with its history, POST /parcels/{code}/events adds an event, and GET /parcels lists with filter by status and limit and offset. I chose the methods by meaning, GET only reads and POST creates, and the codes 400 for bad input, 404 for unknown parcels, 405 for a wrong method and 409 when the status change is not allowed. The router maps urls to handlers and docs/api.md lists everything.",
        "terse": "whole project is REST API: POST /parcels create and give tracking code 201, GET /parcels/{code} with history, POST events add event, GET /parcels list with status filter and limit offset. GET read, POST create. codes 400 bad input, 404 unknown, 405 wrong method, 409 status not allowed. router map url to handler.",
    },
    "p:parcel-tracker:job_fit.2": {
        "fluent": "The data is in sqlite with two tables, parcels and events, linked by a foreign key, and a composite index on the events by parcel and time. The status of a parcel is not stored, it is found with a subquery that takes the status of the latest event, and the list query joins it and filters by status with limit and offset. The store module has all the queries and the tests use an in-memory database.",
        "terse": "sqlite two tables parcels and events with foreign key, composite index on events by parcel and time. status not stored, found with subquery of the latest event, list query filter by status with limit and offset. store module has all queries, tests use in-memory db.",
    },
    "p:parcel-tracker:mechanism.connect": {
        "fluent": "connect opens a sqlite3 connection to the database file, sets row_factory to sqlite3.Row so I can use the columns by name, and runs PRAGMA foreign_keys = ON, because sqlite ignores REFERENCES unless it is switched on, and it has to be done again for every new connection. Then it returns the connection. The server calls it once per request.",
        "terse": "connect open sqlite3 connection to the file, row_factory sqlite3.Row to use columns by name, then PRAGMA foreign_keys = ON because sqlite ignore REFERENCES if not on, and must do for every new connection. return it. server call it once per request.",
    },
    "p:parcel-tracker:mechanism.init_db": {
        "fluent": "init_db opens schema.sql, reads all of it and runs it with executescript, which creates the parcels and events tables and the index if they do not exist yet, and then commits. It is safe to call every start of the server because the statements say IF NOT EXISTS.",
        "terse": "init_db open schema.sql, read all and run with executescript, make tables parcels and events and the index if not exist, then commit. safe to call every start because IF NOT EXISTS.",
    },
    "p:parcel-tracker:mechanism.main": {
        "fluent": "The seed script takes how many parcels to create, 12 by default, and an optional database file name, parcels.db by default. It makes a random generator with a fixed seed of 7, connects, creates the tables, and for each parcel picks a sender and recipient and two different towns, creates the parcel with a random weight and finds its id. Then it picks how many steps of the journey the parcel has made and adds those events in order, so the sample data has parcels at all stages.",
        "terse": "seed script take how many parcels (12 default) and db file (parcels.db). make random generator fixed seed 7, connect, init tables. for each parcel pick sender recipient and two towns, create parcel with random weight, find id. then pick how many journey steps and add events in order, so parcels at all stages.",
    },
    "p:parcel-tracker:name_decision": {
        "fluent": "The status of a parcel is not a column. It is the status of its latest event, found with a subquery, so there is nothing on the parcels table that can disagree with the event history. The price is a slower list query, which I accepted and covered with an index on the events. I also validate request bodies in one place and use three error classes that the server turns into 400, 404 and 409.",
        "terse": "status is not a column. it is the status of latest event, found with subquery, so nothing can disagree with history. price is slower list query, i accept and add index on events. also validate bodies in one place, three error classes become 400 404 409.",
    },
    "p:parcel-tracker:own_extend": {
        "fluent": "server.py already uses one thread per request and one connection each, so for a hundred times more parcels the first problem is the list query that finds the latest event with a subquery for every parcel. I would add a cached current status column maintained in the same transaction as the event, or a view, and keep the limit and offset paging, maybe switching to a keyset cursor. That touches store.py and schema.sql, the list handler in server.py, and the tests. If the traffic grew too, I would not use the standard library server any more but a real WSGI server.",
        "terse": "server.py already thread per request, connection each. with 100 times more parcels the list query with subquery per parcel is first problem. i add cached current status column updated in same transaction as event, keep limit offset, maybe keyset cursor. touch store.py, schema.sql, list handler in server.py, tests. for more traffic use real WSGI server.",
    },
    "p:parcel-tracker:own_parts": {
        "fluent": "I wrote everything myself as a learning project: the schema, the store with the queries and status rules, the tracking code with its check character, validation, the errors, the router, the http handler, the seed and demo scripts and the tests. I used only the standard library, http.server and sqlite3. The only thing I did not invent is the idea of a check character, which I took from how parcel codes work and which I explain in tracking.py.",
        "terse": "i write everything myself as learning project: schema, store with queries and status rules, tracking code with check character, validation, errors, router, http handler, seed and demo, tests. only standard library http.server and sqlite3. check character idea i take from how parcel codes work.",
    },
    "p:parcel-tracker:purpose": {
        "fluent": "Parcel Tracker is a small REST API to track parcels, courier style, built with only the Python standard library. You create a parcel and get a tracking code, add events like picked up, in transit and delivered with rules about which status can follow which, look up a parcel with its history and list parcels filtered by status in pages. The parts are db and schema for sqlite, store for queries and rules, tracking for codes, validate, errors, router and server.",
        "terse": "small REST API to track parcels, only python standard library. create parcel get tracking code, add events picked up, in transit, delivered with rules which status can follow, lookup with history, list filter by status in pages. parts: db, schema, store, tracking, validate, errors, router, server.",
    },
    "p:parcel-tracker:test_assert.test_bad_content_len": {
        "fluent": "It sends POST /parcels requests whose Content-Length header is abc or minus one. urllib always sends a correct length, so the test goes one level lower with http.client and putrequest to write the wrong header by hand. It checks that the server answers 400 with a JSON error and does not crash or hang. It would catch the bug where the handler calls int on the header without catching the ValueError, or tries to read a negative number of bytes.",
        "terse": "send POST /parcels with Content-Length abc or -1. urllib always correct length so test use http.client putrequest to write wrong header by hand. check server answer 400 json error, no crash or hang. catch bug if handler do int on header without catch ValueError or read negative bytes.",
    },
    "p:parcel-tracker:why.foreign_key": {
        "fluent": "The events table references the parcels table, so the database itself refuses an event for a parcel that does not exist, and no orphan events can be left behind by a bug in my code. The surprise was that sqlite ignores REFERENCES unless PRAGMA foreign_keys is switched on for every connection, so connect does that. The trade-off is a small cost on every insert and that I need the pragma on every new connection.",
        "terse": "events table reference parcels, so database refuse event for parcel not exist, no orphan events from bug in my code. surprise: sqlite ignore REFERENCES unless PRAGMA foreign_keys on for every connection so connect do it. trade-off small cost on insert and pragma each connection.",
    },
    "p:parcel-tracker:why.seeded_rng": {
        "fluent": "The seed script makes sample data and I want every run to create the same parcels, so that the demo, the docs and the screenshots and my own debugging always match. A random generator with a fixed seed of 7 does that. The trade-off is that the sample data is not really random, so it can hide a bug that only a different data set would show, but for a demo that is fine.",
        "terse": "seed script make sample data and i want same parcels every run, for demo, docs and debug. random generator fixed seed 7 do that. trade-off: data not really random, can hide bug a different set would show, ok for demo.",
    },
    "p:parcel-tracker:why.sql_index": {
        "fluent": "The index is on the events by parcel id, time and id. Almost every query asks for the events of one parcel in time order, or for its latest event, which is how the current status is found. Without the index sqlite would scan the whole events table for every parcel, and the list query would be slow when there are many events. With the composite index the events of one parcel are already in order. The price is a little extra work on every insert and some disk space.",
        "terse": "index on events by parcel id, time and id. nearly every query ask events of one parcel in time order or the latest event, that is how status found. without index sqlite scan all events for every parcel, list slow with many events. composite index already in order. price: little work on insert and some disk.",
    },
    "p:parcel-tracker:why.transactions": {
        "fluent": "init_db runs the whole schema script and then commits once, so the tables and the index are created together. If it stopped half way I would not be left with a database that has the parcels table but not the events table. For the same reason the store functions that change several rows do it on one connection and commit at the end, so a request either does everything or nothing.",
        "terse": "init_db run whole schema script then commit once, so tables and index created together. if stop half way not left with parcels table and no events table. same reason store functions that change several rows use one connection and commit at the end, all or nothing.",
    },
}
