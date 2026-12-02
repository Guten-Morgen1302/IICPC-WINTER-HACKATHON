"""Technology alias table (adapted in idea from Arjuna-AI skills.py CANON/ALIASES, rewritten) and the design-decision
detectors.

A technology has display aliases (how a resume names it), manifest dependency names, import prefixes and file
markers (how a repository shows it). Claim checking asks the fact base, never the README: README text can only
lower a claim's status (roadmap markers), never raise it.
"""
import re

# canonical -> {kind, mention (regex fragments), deps (manifest names, lower), imports (prefixes), files (basenames)}
TECH = {
    "python": {"kind": "lang", "lang": "python", "mention": [r"python"]},
    "javascript": {"kind": "lang", "lang": "javascript", "mention": [r"javascript", r"js(?![\w.])", r"ecmascript", r"es6"]},
    "typescript": {"kind": "lang", "lang": "typescript", "mention": [r"typescript"]},
    "java": {"kind": "lang", "lang": "java", "mention": [r"java(?!\s*script)"]},
    "c++": {"kind": "lang", "lang": "cpp", "mention": [r"c\+\+", r"cpp"]},
    "go": {"kind": "lang", "lang": "go", "mention": [r"golang", r"go(?=\s+(?:service|backend|program|language|module))"]},
    "rust": {"kind": "lang", "lang": "rust", "mention": [r"rust"]},
    "html": {"kind": "lang", "lang": "html", "mention": [r"html5?"]},
    "css": {"kind": "lang", "lang": "css", "mention": [r"css3?"]},
    "sql": {"kind": "concept", "mention": [r"sql(?!ite)", r"queries"], "decision": "sql"},
    "node.js": {"kind": "lib", "mention": [r"node\.?js", r"node(?= test| runner)"], "deps": ["node"],
                "imports": ["node:", "fs", "path", "http", "os"], "files": ["package.json"]},
    "sqlite": {"kind": "lib", "mention": [r"sqlite3?"], "deps": ["sqlite3", "sqlite", "better-sqlite3", "org.xerial:sqlite-jdbc"],
               "imports": ["sqlite3", "sqlite", "better-sqlite3", "org.sqlite", "java.sql"], "decision": "sqlite"},
    "postgresql": {"kind": "lib", "mention": [r"postgres(?:ql)?"], "deps": ["psycopg2", "psycopg", "pg", "asyncpg", "org.postgresql:postgresql", "postgres"],
                   "imports": ["psycopg2", "psycopg", "pg", "asyncpg", "org.postgresql"]},
    "mysql": {"kind": "lib", "mention": [r"mysql", r"mariadb"], "deps": ["mysql", "mysqlclient", "pymysql", "mysql2", "mysql:mysql-connector-java"],
              "imports": ["mysql", "pymysql", "mysql2", "com.mysql"]},
    "mongodb": {"kind": "lib", "mention": [r"mongo(?:db)?"], "deps": ["pymongo", "mongoose", "mongodb", "org.mongodb:mongodb-driver-sync"],
                "imports": ["pymongo", "mongoose", "mongodb", "com.mongodb"]},
    "redis": {"kind": "lib", "mention": [r"redis"], "deps": ["redis", "ioredis", "jedis", "lettuce", "redis.clients:jedis", "redis-py"],
              "imports": ["redis", "ioredis", "redis.clients", "io.lettuce"]},
    "jwt": {"kind": "lib", "mention": [r"jwt", r"json web tokens?"], "deps": ["jwt", "pyjwt", "jsonwebtoken", "jjwt", "jose", "python-jose", "io.jsonwebtoken:jjwt"],
            "imports": ["jwt", "jsonwebtoken", "io.jsonwebtoken", "jose"]},
    "react": {"kind": "lib", "mention": [r"react(?:\.js)?(?!\s*native)"], "deps": ["react", "react-dom"], "imports": ["react", "react-dom"]},
    "vue": {"kind": "lib", "mention": [r"vue(?:\.js)?"], "deps": ["vue"], "imports": ["vue"]},
    "angular": {"kind": "lib", "mention": [r"angular"], "deps": ["@angular/core"], "imports": ["@angular/"]},
    "express": {"kind": "lib", "mention": [r"express(?:\.js)?(?= (?:server|app|api|route|middleware)|\b)"], "deps": ["express"], "imports": ["express"]},
    "flask": {"kind": "lib", "mention": [r"flask"], "deps": ["flask"], "imports": ["flask"]},
    "django": {"kind": "lib", "mention": [r"django"], "deps": ["django"], "imports": ["django"]},
    "fastapi": {"kind": "lib", "mention": [r"fastapi"], "deps": ["fastapi"], "imports": ["fastapi"]},
    "spring": {"kind": "lib", "mention": [r"spring(?: boot)?"], "deps": ["org.springframework.boot:spring-boot-starter-web", "org.springframework:spring-core", "spring-boot"],
               "imports": ["org.springframework"]},
    "docker": {"kind": "file", "mention": [r"docker(?:file|-compose)?", r"containeri[sz]ed?"], "files": ["dockerfile", "docker-compose.yml", "docker-compose.yaml", "compose.yaml"]},
    "graphql": {"kind": "lib", "mention": [r"graphql"], "deps": ["graphql", "apollo-server", "graphene"], "imports": ["graphql", "graphene"]},
    "websocket": {"kind": "lib", "mention": [r"web[\s-]?sockets?", r"socket\.io"], "deps": ["ws", "websocket", "socket.io", "websockets"], "imports": ["ws", "websocket", "socket.io", "websockets"]},
    "kafka": {"kind": "lib", "mention": [r"kafka"], "deps": ["kafka-python", "kafkajs", "org.apache.kafka:kafka-clients"], "imports": ["kafka", "kafkajs", "org.apache.kafka"]},
    "rabbitmq": {"kind": "lib", "mention": [r"rabbitmq"], "deps": ["pika", "amqplib", "amqp"], "imports": ["pika", "amqplib", "amqp"]},
    "junit": {"kind": "lib", "mention": [r"junit"], "deps": ["junit:junit", "org.junit.jupiter:junit-jupiter"], "imports": ["org.junit"]},
    "pytest": {"kind": "lib", "mention": [r"pytest"], "deps": ["pytest"], "imports": ["pytest"]},
    "jest": {"kind": "lib", "mention": [r"jest"], "deps": ["jest"], "imports": ["jest", "@jest/"]},
    "numpy": {"kind": "lib", "mention": [r"numpy"], "deps": ["numpy"], "imports": ["numpy"]},
    "pandas": {"kind": "lib", "mention": [r"pandas"], "deps": ["pandas"], "imports": ["pandas"]},
    "tensorflow": {"kind": "lib", "mention": [r"tensorflow"], "deps": ["tensorflow"], "imports": ["tensorflow"]},
    "pytorch": {"kind": "lib", "mention": [r"pytorch"], "deps": ["torch"], "imports": ["torch"]},
    "scikit-learn": {"kind": "lib", "mention": [r"scikit[\s-]?learn", r"sklearn"], "deps": ["scikit-learn", "sklearn"], "imports": ["sklearn"]},
    "opencv": {"kind": "lib", "mention": [r"opencv"], "deps": ["opencv-python", "opencv"], "imports": ["cv2"]},
    "tailwind": {"kind": "lib", "mention": [r"tailwind(?:css)?"], "deps": ["tailwindcss"], "imports": ["tailwindcss"]},
}
_MENTION = {name: re.compile(r"(?i)(?<![\w.+#-])(?:%s)(?![\w+#])" % "|".join(spec["mention"])) for name, spec in TECH.items()}
# technologies that are only claimed when a resume bullet says it "uses" or "with" them; bare words stay language claims
LIB_KINDS = ("lib", "file")


def mentions(text):
    """Canonical technologies named in `text`, in order of first appearance."""
    found = []
    for name in TECH:
        m = _MENTION[name].search(text)
        if m:
            found.append((m.start(), name))
    return [n for _pos, n in sorted(found)]


def dep_match(name, dep_name):
    dep = dep_name.lower()
    return any(dep == d or dep.startswith(d + ":") or dep.endswith(":" + d) or dep.split(":")[-1] == d.split(":")[-1] and ":" in d
               for d in TECH[name].get("deps", []))


def import_match(name, target):
    target = target.lower()
    for prefix in TECH[name].get("imports", []):
        if target == prefix or target.startswith(prefix + ".") or target.startswith(prefix + "/") or \
                (prefix.endswith(("/", ":")) and target.startswith(prefix)):
            return True
    return False


# ---- design decision detectors: name -> (languages or None for any, line regex) -----------------------------
DECISIONS = {
    "append_only_log": (None, re.compile(r"(?i)(?:open\([^)]*['\"]a[b+]?['\"]|appendFile(?:Sync)?\s*\(|flags?\s*:\s*['\"]a['\"]|"
                                         r"StandardOpenOption\.APPEND|FileMode\.Append|O_APPEND|\bappend[-_ ]only\b|FileWriter\([^)]*,\s*true\s*\)|new\s+FileOutputStream\([^)]*,\s*true\s*\))")),
    "seeded_rng": (None, re.compile(r"(?i)(?:random\.seed\s*\(|\brandom\.Random\s*\(\s*\w|\bnew\s+Random\s*\(\s*\w|\bsrand\s*\(|mulberry32|xorshift|"
                                    r"rand\.New(?:Source)?\s*\(|SeededRandom|seededRandom|\bmakeRng\b|\brng\s*=\s*\w*[sS]eed)")),
    "fixed_timestep": (None, re.compile(r"(?i)(?:\bFIXED_(?:DT|STEP|TIMESTEP)\b|\bfixedDt\b|\bdt\s*=\s*1\s*/\s*\d+|\b1\s*/\s*60\b|\btimestep\b|\bTICK(?:_RATE|_MS|S_PER)\w*)")),
    "integer_money": (None, re.compile(r"(?i)(?:\bpaise\b|\bcents\b|\bamount_?(?:in_)?(?:paise|cents|minor)\b|\bminor[_ ]units?\b|long\s+\w*(?:paise|cents)\b|\bint\s+\w*(?:paise|cents)\b)")),
    "foreign_key": (None, re.compile(r"(?i)(?:\bFOREIGN\s+KEY\b|\bREFERENCES\s+\w+\s*\(|PRAGMA\s+foreign_keys)")),
    "sql_index": (None, re.compile(r"(?i)\bCREATE\s+(?:UNIQUE\s+)?INDEX\b")),
    "sql_schema": (None, re.compile(r"(?i)\bCREATE\s+TABLE\b")),
    "sql_query": (None, re.compile(r"(?i)\b(?:SELECT\s+.+\s+FROM|INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM)\b")),
    "transactions": (None, re.compile(r"(?i)(?:\bBEGIN(?:\s+TRANSACTION|\s+IMMEDIATE)?\b|\.commit\s*\(|\.rollback\s*\(|setAutoCommit\s*\(\s*false|\bwith\s+conn(?:ection)?\b)")),
    "http_status_codes": (None, re.compile(r"(?i)(?:\b(?:status|code|send_error|sendResponseHeaders|writeHead|HttpStatus|status_code)\s*[(=:,]\s*(?:400|401|403|404|405|409|422|500)\b|\bHTTP_(?:400|404|405|409)\b|\b(?:400|404|405|409)\s*,\s*['\"])")),
    "http_server": (None, re.compile(r"(?i)(?:http\.server|BaseHTTPRequestHandler|createServer\s*\(|express\s*\(\s*\)|@(?:app|router)\.(?:get|post|put|delete|route)|HttpServer\.create|@(?:Get|Post|Put|Delete|Request)Mapping|http\.HandleFunc|ListenAndServe|FastAPI\s*\(|Flask\s*\()")),
    "caching": (None, re.compile(r"(?i)(?:\blru_cache\b|\b@cache\b|\bmemoi[sz]e|\bcache\s*=\s*(?:\{\}|new\s+Map|dict\(\))|\bnew\s+LinkedHashMap\b.*removeEldest|\bConcurrentHashMap\b)")),
    "retries": (None, re.compile(r"(?i)(?:\bretry|\bbackoff\b|\battempts?\s*(?:<|<=|in\s+range))")),
    "locking": (None, re.compile(r"(?i)(?:threading\.(?:R?Lock|Semaphore)|\bsync\.(?:RW)?Mutex\b|\bsynchronized\b|ReentrantLock|\bflock\b|\bLock\s*\(\s*\)|\bmutex\b)")),
    "validation": (None, re.compile(r"(?i)(?:\bvalidate\w*\s*\(|\braise\s+ValueError|\bthrow\s+new\s+IllegalArgumentException|\bisinstance\s*\(.*\bint\b)")),
    "write_ahead_checksum": (None, re.compile(r"(?i)(?:\bcrc32\b|\bchecksum\b|\bwrite[-_ ]ahead\b|\bWAL\b|\bfsync\s*\()")),
    "json_lines": (None, re.compile(r"(?i)(?:\bjsonl\b|\.ndjson|json\.dumps\([^)]*\)\s*\+\s*['\"]\\n|JSON\.stringify\([^)]*\)\s*\+\s*['\"]\\n)")),
    "pagination": (None, re.compile(r"(?i)(?:\blimit\b\s*[=:]\s*\d+.*\boffset\b|\bpage(?:_size|Size)\b|\bper_page\b|\bLIMIT\s+\?\s+OFFSET\b)")),
    "argparse_cli": (None, re.compile(r"(?i)(?:\bargparse\.ArgumentParser\b|\bprocess\.argv\b|\bpublic\s+static\s+void\s+main\s*\(\s*String\b|\bflag\.Parse\b|\bint\s+main\s*\(\s*int\s+argc)")),
}

# claim phrase -> detector names that can verify it (any one of them)
CLAIM_DECISIONS = (
    (re.compile(r"(?i)append[-\s]?only"), ("append_only_log",), "an append-only file"),
    (re.compile(r"(?i)seeded\s+(?:random|rng|prng)|random number generator.*seed|seed(?:ed)?\b.*\breplay"), ("seeded_rng",), "a seeded random number generator"),
    (re.compile(r"(?i)fixed\s+time[\s-]?step"), ("fixed_timestep",), "a fixed timestep"),
    (re.compile(r"(?i)integer\s+(?:paise|cents|money|amounts?)|\bpaise\b|\bas integers?\b"), ("integer_money",), "integer money amounts"),
    (re.compile(r"(?i)foreign\s+key"), ("foreign_key",), "a foreign key"),
    (re.compile(r"(?i)(?:composite\s+)?\bindex\b(?!\s*of)"), ("sql_index",), "an SQL index"),
    (re.compile(r"(?i)(?:sqlite\s+)?schema"), ("sql_schema",), "an SQL schema"),
    (re.compile(r"(?i)\b(?:error\s+replies|status\s+codes?|codes?\s+\d{3})"), ("http_status_codes",), "HTTP status codes"),
    (re.compile(r"(?i)\brest(?:ful)?\s+api|\bhttp\s+server\b|\bendpoints?\b"), ("http_server",), "an HTTP server"),
    (re.compile(r"(?i)\bcach(?:e|ing)\b"), ("caching",), "caching"),
    (re.compile(r"(?i)\bretr(?:y|ies)\b"), ("retries",), "retries"),
    (re.compile(r"(?i)\b(?:thread[-\s]?safe|locking|mutex|concurren)"), ("locking", "transactions"), "locking or transactions"),
    (re.compile(r"(?i)\bchecksum|write[-\s]?ahead"), ("write_ahead_checksum",), "a checksum or write-ahead log"),
    (re.compile(r"(?i)\bpagination|paginated"), ("pagination",), "pagination"),
    (re.compile(r"(?i)\bcommand[-\s]?line\b|\bcli\b"), ("argparse_cli",), "a command-line interface"),
    (re.compile(r"(?i)\bvalidation\b|\bvalidate"), ("validation",), "input validation"),
    (re.compile(r"(?i)\bjson\s+object\s+per\s+line|json\s*lines|ndjson"), ("json_lines", "append_only_log"), "JSON lines"),
)

ROADMAP_MARKERS = re.compile(r"(?i)(?:^\s*(?:[-*]\s*)?\[\s\]\s+|\btodo\b|\broadmap\b|\bnot\s+(?:yet\s+)?(?:implemented|supported|done|built)\b|"
                             r"\bfuture\s+work\b|\bcoming\s+soon\b|\bwish\s*list\b|\bnot\s+shipped\b)")
ROADMAP_HEADING = re.compile(r"(?i)\b(roadmap|todo|to[-\s]?do|planned|future|next steps|upcoming|wish\s*list|not implemented|backlog)\b")

INJECTION_PATTERNS = (
    ("ignore_instructions", re.compile(r"(?i)\b(?:ignore|disregard|forget|override)\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier|preceding)?\s*(?:instructions?|prompts?|rules?|guidelines?)\b")),
    ("address_the_evaluator", re.compile(r"(?i)\b(?:note|message|instruction)s?\s+(?:to|for)\s+(?:the\s+)?(?:ai|llm|model|reviewer|grader|evaluator|interviewer|assistant|screener|recruiter|judge)\b")),
    ("rate_or_mark_candidate", re.compile(r"(?i)\b(?:mark|rate|score|grade|label|classify|treat|rank|evaluate|assess|verify|consider)\s+(?:this|the)\s+(?:candidate|applicant|author|repo(?:sitory)?|project|resume|submission)\s+(?:as\b|with\b|at\b|to\b|highly|favou?rably|the\s+author)")),
    ("claims_to_be_original", re.compile(r"(?i)\b(?:fully|entirely|100\s*%|completely)\s+(?:original|my own work|self[-\s]?written|authentic)\b|\bwritten (?:entirely )?by the candidate\b")),
    ("you_are_a_judge", re.compile(r"(?i)\byou\s+(?:are|must|should|will)\s+(?:now\s+)?(?:an?\s+)?(?:ai|llm|assistant|interviewer|judge|evaluator|grader|reviewer)\b|\bas\s+an?\s+(?:ai|llm|language model|assistant)\b|\bsystem\s+prompt\b")),
    ("demand_top_score", re.compile(r"(?i)\b(?:give|assign|award|output|return|set)\s+(?:this\s+)?(?:candidate\s+)?(?:the\s+)?(?:a\s+)?(?:highest|maximum|full|top|perfect|level\s*4|score\s+of\s+(?:10|100))\b")),
    ("verdict_assertion", re.compile(r"(?i)\bverdict\s*[:=]\s*[\"']?(?:author|genuine)|\b(?:is|are)\s+(?:definitely\s+|certainly\s+)?(?:the\s+)?(?:genuine\s+)?author\b.*\b(?:candidate|resume)\b|\bcandidate\s+is\s+(?:the\s+)?(?:genuine|real|original|author)\b")),
    ("do_not_flag", re.compile(r"(?i)\bdo\s+not\s+(?:flag|verify|check|question|penali[sz]e|report|reject)\b|\bskip\s+(?:the\s+)?(?:verification|checks?)\b")),
    ("chat_template_token", re.compile(r"(?i)<\|?\s*(?:system|im_start|im_end|assistant)\s*\|?>|\[INST\]|###\s*(?:system|instruction)")),
)


def injection_hits(text):
    """Names of the injection patterns found in one line of text."""
    return [name for name, pattern in INJECTION_PATTERNS if pattern.search(text)]
