
# Research

## 1. How interviews are done today

When someone applies for a software development role, the interviewer normally looks at their resume, previous projects, GitHub repositories and technical skills.

One common approach is to ask the candidate to explain a project they have mentioned in their resume. The interviewer may ask why they used a particular technology, how a feature works, what problems they faced and what they would change if they built it again.

The problem is that having a good project does not always mean the candidate understands it. Someone can copy a repository, follow a tutorial or generate code using AI and still prepare a good explanation from the README.

At the same time, a person who actually built the project might not be very good at explaining things in English.

I wanted to study how an interviewer could check actual understanding without depending too much on how confidently someone speaks.

## 2. Existing tools

I looked at the public documentation of a few existing AI interview platforms. I did not personally conduct interviews using these platforms.

### HackerRank Chakra

HackerRank uses AI to conduct interviews based on a job description. It evaluates answers using rubrics and provides references to the interview transcript.

It also has features related to interview integrity and detecting AI-generated responses.

I liked the idea of evaluating candidates against predefined requirements. However, I could not find enough information about how repeatable its scores are or how accurately it detects AI-generated answers.

### CodeSignal

CodeSignal provides structured AI interviews, follow-up questions and evaluation reports.

The structured approach is useful because candidates can be evaluated against similar expectations.

However, the documentation I read did not explain how the model produces a score or whether replaying the same interview would produce exactly the same result.

### CoderPad

CoderPad allows interviewers to observe candidates writing code. Features like code playback and paste-event tracking can help interviewers understand how a candidate reached a solution.

This works well for live coding. My problem is slightly different because I need to evaluate projects that the candidate has already built.

### HireVue

HireVue generates interview questions using job requirements and supports follow-up questions. It also provides evaluation rubrics, audit logs and interview evidence.

I found the idea of connecting scores with evidence useful. However, I could not find detailed information about its scoring implementation.

### Mercor

Mercor uses AI interviews based on resumes and job descriptions. It also considers information from public profiles such as GitHub.

This is relevant to my problem because it connects candidate information with technical interviews.

However, the public information I read did not explain its exact scoring methods.

## 3. What I learned from existing systems

Most of the systems I studied focus on interview conversations, coding performance or matching candidates against job requirements.

I wanted to focus more on evidence available inside the candidate's actual project.

For example, if a candidate claims they implemented caching, the interviewer should be able to find the relevant implementation and ask questions about it.

A good answer should not receive credit just because it sounds technical.

Another thing I wanted was reproducibility. If the repository, questions and answers are the same, the result should also be the same.

## 4. Methods I studied for understanding code

### Reading the README

This was the simplest approach.

A README usually explains what the project does, its features and the technologies used.

The problem is that anyone can read it before an interview. It may also describe features that are planned but not implemented.

I decided to use README information as context rather than proof.

### Static code analysis

I studied how the system could extract information without running the candidate's code.

Useful information includes:

- Functions and classes
- Imports
- Dependencies
- Configuration files
- Tests
- File structure
- Relationships between different components

These facts help generate questions about the actual implementation.

I preferred this approach because running an unknown repository can create security problems.

### Git history

Git history provides additional information about how a project developed.

I considered commit dates, author information, commit size and the distribution of changes.

However, Git history cannot independently prove ownership.

A genuine developer might squash commits, work in a team or import their own project into a new repository.

Because of this, I decided to use Git history as a supporting signal rather than a final decision.

I also looked at research on source-code authorship attribution. The results mentioned in one paper's abstract suggested that identifying authors from coding style does not generalise well to some coursework settings.

I did not use coding style as an ownership signal.

## 5. Selecting interview questions

Generic questions such as "Why did you use Python?" are easy to prepare for.

I wanted questions that require the candidate to understand something specific about their implementation.

Questions can be based on:

- Why a particular function exists
- How two components interact
- What happens when an operation fails
- Why a dependency was selected
- What a particular test checks
- How a feature changed between commits

I also considered how easily a question could be answered by looking up information.

Questions that require reasoning about multiple facts are generally more useful than questions asking for a single function name.

The interview has a limited question budget, so question selection needs to focus on useful evidence.

## 6. Methods for judging answers

### Keyword matching

My first approach was lexical matching.

The system checks whether an answer contains important terms connected to the expected evidence.

This is fast, deterministic and easy to debug.

Its main weakness is that a correct answer might use different words.

### Sentence embeddings

I tried a sentence encoder using all-MiniLM-L6-v2.

Instead of depending entirely on exact words, embeddings help identify similar meanings between sentences.

The encoder performed slightly better than lexical matching, especially for paraphrased answers.

I selected it as the default judge while keeping lexical matching as a fallback.

### Natural language inference

I also tested an NLI model to identify whether an answer supports or contradicts a statement.

The idea was useful, but the model incorrectly flagged 13 out of 218 genuine answers as contradictions.

Since wrongly accusing a genuine candidate is a serious problem, I rejected this approach.

### Local large language model

I implemented another judge using Qwen3-4B.

It could return structured outputs, but inference on my CPU took around 50 to 90 seconds per answer.

This exceeded the allowed response time.

I attempted a GPU experiment on Kaggle, but the run remained queued. I therefore have no GPU performance or accuracy results.

## 7. Deciding when to stop an interview

I studied Wald's Sequential Probability Ratio Test.

The basic idea is to collect evidence gradually instead of asking every candidate the same number of questions.

Each answer contributes to a running evidence score. The interview can stop when enough evidence is available.

I used different boundaries for accepting and rejecting authorship because I consider a false accusation more serious than leaving a dishonest candidate inconclusive.

Real interview answers are not independent, so I limited the contribution from repeated questions about the same topic.

The statistical error targets are design goals, not proven real-world accuracy rates.

## 8. Main problems an AI interviewer should handle

- Candidates repeating the README without understanding the code.
- Confident answers containing incorrect information.
- Prompt injection inside repositories or interview answers.
- Incorrect or invented evidence citations.
- Bias towards candidates with better English.
- Unsafe repository contents.
- Incomplete or misleading Git history.
- Different results when the same interview is repeated.

My main research conclusion was that AI should help understand answers, but the final decision should remain connected to verifiable evidence and explicit rules.

## 9. Sources

- HackerRank Chakra public documentation
- CodeSignal AI Interviewer documentation
- CoderPad product documentation
- HireVue AI Interviewer documentation
- Mercor public documentation
- Wald, Sequential Tests of Statistical Hypotheses, 1945
- arXiv:2608.00227 and arXiv:2603.01775, abstracts only
- Internal experiments in docs/ablation.md and docs/calibration.md

The commercial tools were studied through their documentation. The experiments were conducted using the sample repositories and answers available in my project.
