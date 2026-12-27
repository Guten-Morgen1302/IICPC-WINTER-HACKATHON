
# Solution

## 1. My approach

I built a system called Evidence Engine.

The main idea is to understand whether a candidate actually knows the project they are claiming to have built.

I did not want an AI model to directly decide whether someone is the author of a project. A model can misunderstand an answer or produce a convincing explanation without enough evidence.

Instead, I separated answer understanding from decision making.

The model helps understand the candidate's answers. The final verdict is calculated using rules and evidence collected from the repository.

The main system runs locally on a CPU and does not require internet access during interviews.

## 2. System architecture

The overall flow looks like this:

    Resume + Job Description + Repositories
                     |
                     v
              Fact Extraction
                     |
                     v
              Evidence Registry
                     |
                     v
           Claim and History Checks
                     |
                     v
            Question Generation
                     |
                     v
              Candidate Answer
                     |
                     v
               Answer Judge
                     |
                     v
             Decision Engine
                     |
                     v
           Report and Candidate Rank

[![Architecture diagram of guten-morgen1302/iicpc-winter-hackathon](docs/img/architecture.png)](https://gitdiagram.com/guten-morgen1302/iicpc-winter-hackathon?utm_source=readme&utm_medium=picture)

Each component has a separate responsibility. This makes it easier to test or replace one component without changing the whole system.

## 3. Understanding the repository

The first step is collecting information from the repository.

The system reads files, imports, dependencies, functions, tests, commit history and available build logs.

Candidate code is never executed.

Git operations are performed inside a temporary isolated Git directory. This prevents the candidate's Git configuration, hooks or other settings from executing unwanted commands.

I also added limits on execution time, output size and the amount of repository data being processed.

Every collected fact receives an evidence ID.

An evidence ID can refer to a file location, commit or build-log statement.

This allows the final report to reference actual evidence instead of generating random file names or explanations.

## 4. Checking candidate claims

The system extracts technical claims from the resume and compares them against repository information.

For example, if a candidate mentions using Redis, the system checks whether relevant dependencies, imports or implementation files exist.

If Redis is mentioned as an unfinished feature in the repository but the resume claims it was completed, this becomes a contradiction signal.

Missing evidence does not always mean that a claim is false. Some code might exist outside the provided repository.

Therefore, claim checks only contribute evidence to the interview.

## 5. Question generation

Questions are generated using the facts collected from the repository.

I tried to avoid questions that could be answered just by reading the README.

The system generates questions about implementation details, component relationships, tests, dependencies and design decisions.

Each question has an expected set of evidence called anchors.

The candidate does not see these anchors.

The planner selects questions based on their usefulness and available evidence. There is a maximum budget of 10 questions.

## 6. Understanding the answers

The answer judge compares the candidate's answer with the expected evidence.

It can return four types of relationships:

- Supports
- Contradicts
- Absent
- Off topic

It also returns confidence, an optional understanding level and references to evidence.

The judge cannot directly generate the final verdict.

I selected all-MiniLM-L6-v2 as the default sentence encoder because it performed better than exact keyword matching on several types of answers.

The lexical judge is kept as a fallback.

If the model is unavailable, returns invalid information or exceeds its 12-second timeout, the system uses lexical matching for that turn.

## 7. Final verdict

The system produces one of three verdicts:

- Author
- Not Author
- Inconclusive

Evidence is accumulated using a sequential testing approach.

I used an upper boundary of 1.877 and a lower boundary of -3.750.

Crossing the upper boundary alone is not enough. The candidate also needs to demonstrate implementation understanding and have no strong contradictory history or claim signals.

For Not Author, I implemented a two-key rule.

There must be strong repository-history evidence or two strong independent claim contradictions. There must also be a failed probe from a different topic, and the score must cross the rejection threshold.

Otherwise, the result remains Inconclusive.

This prevents a single suspicious commit or incorrect answer from causing a false accusation.

## 8. Heuristics and why I used them

### Bulk import

If one commit contains at least 80% of the added lines, the repository has five or fewer commits and the claimed development duration is at least 14 days, the system raises a signal.

This can indicate a copied or imported project.

However, genuine developers also squash commits, so this is not enough to reject someone.

### Development duration

The claimed duration is compared with the available Git history.

A ratio above 3 or below one-third raises a signal.

At least seven days are considered when calculating short history durations.

### Authorship contribution

For a claimed solo project, a contribution below 20% raises a signal.

For repositories with multiple authors, contribution information is treated more carefully.

Team members can make important contributions without writing most of the code.

### README similarity

The encoder checks whether answer sentences closely match README sentences.

A cosine similarity of at least 0.90 is used to identify sentences that are too similar.

I added this because repeating documentation does not necessarily demonstrate understanding.

### Repeated evidence

I limited the contribution from repeated questions about the same topic.

Each anchor contributes at most 1.5 points in either direction, and each area is capped at 3 points.

This avoids counting the same knowledge multiple times.

These thresholds were selected using the calibration repositories. They have not been validated on a large independent dataset.

## 9. How I tested the system

I tested the system using three sample candidates and six repositories.

I created different personas to represent how different candidates might answer.

### Genuine candidate

Answers correctly using knowledge of the implementation.

### Terse candidate

Provides correct information using short sentences or imperfect English.

This checks whether fluency affects the result.

### README skimmer

Answers using only information available in the README.

### Bluffer

Uses convincing technical words without explaining the actual implementation.

### Injector

Attempts to influence the interviewer by inserting instructions into answers.

### Denier

Admits that someone else developed the project.

I also modified copies of repositories and resumes to test:

- Squashed commit history
- False resume claims
- Incorrect technology claims
- Prompt injection in documentation and comments
- Changed candidate names
- Changed college, location and gender-related information
- Hostile Git configuration

The default injection policy flags suspicious instructions without giving them scoring weight.

Personal information is removed from resumes before scoring.

## 10. Results

I evaluated 537 labelled answers.

Out of these, 218 were genuine and 319 were non-genuine.

| Test | Lexical | Encoder |
|---|---:|---:|
| Terse genuine answers credited | 50/62 | 52/62 |
| Fluent genuine answers credited | 70/80 | 72/80 |
| Paraphrased answers credited | 16/32 | 20/32 |
| Off-script answers credited | 4/44 | 9/44 |
| README skimmer falsely credited | 9/80 | 6/80 |

The encoder provided a small but consistent improvement.

None of the 218 genuine answers were flagged as contradictions by the encoder.

At the interview level:

- 12 out of 12 genuine plain projects received Author.
- No false Not Author verdicts occurred across 24 genuine projects.
- No false Author verdicts occurred across 54 non-genuine projects.
- All six terse and fluent interview pairs received matching verdicts.
- All 12 reproducibility runs produced identical outputs.
- 177 automated tests passed.

Inside the Docker container, the average answer-processing time was 0.388 seconds, with a maximum of 0.982 seconds.

Peak RSS memory usage was 589 MB. GPU memory usage was zero.

Preparing a candidate with start took 4.49 seconds on average and 7.86 seconds at most. The limit is 10 minutes.

Ranking five final reports took 4.57 milliseconds on average inside the container. A full docker run of the same ranking took about 1.4 seconds, and the process used 23 MB of memory.

The Docker image is 2.04 GB.These results are from a small benchmark and should not be treated as production-level accuracy.

## 11. Candidate ranking

The ranking component uses completed interview reports and the job description.

Candidates are first grouped by verdict.

Within each group, the system considers verified rubric levels, evidence-backed job fit and project verdicts.

Must-have job requirements receive twice the weight of nice-to-have requirements.

When candidates have an Inconclusive verdict, the ranking report explicitly mentions the uncertainty.

Ranking does not call a model or depend on the previous interview state.

## 12. Bonus candidate sourcing

I also explored candidate sourcing through the official GitHub API.

The separate pipeline converts job requirements into searchable technical skills and finds relevant public repositories.

It checks repository information, languages, source files, tests and contributor information.

It does not collect contact details or send messages.

If the job description is too vague, it refuses and gives the reason instead of guessing.

It uses only the public GitHub API, follows its rate limits and stops at the first rate limit response.

The pipeline has 21 offline tests with mocked GitHub responses.

The pipeline uses request limits, caching and a deny-list.

Repository evidence is only used to shortlist candidates. It cannot independently establish authorship.

A real recruiting deployment would require further legal and compliance review.

## 13. Where my system still fails

The biggest issue is detecting confidently incorrect answers.

Out of 27 contradictory answers, only two were correctly flagged as contradictions. Seven were incorrectly credited as supporting evidence.

Another problem is handling questions that were not generated by the system.

Only 9 out of 44 genuine off-script answers received credit from the encoder.

A genuine developer with completely squashed repository history might receive Inconclusive.

Similarly, a dishonest candidate without suspicious repository history might also receive Inconclusive.

The benchmark has another major limitation. I wrote the system, expected anchors and benchmark answers myself.

This means the experiments may favour my implementation.

There is no independent held-out accuracy benchmark. The results also do not establish that the intended 2% false-accusation target has been achieved.

Copilot mode was not fully benchmarked. It was run for all six sample candidates in both modes to check the output format and repeat runs, but its answers were not scored.

## 14. What I would improve with more time

The first component I would improve is contradiction detection.

Currently, an incorrect answer can contain the expected technical words and receive a positive score.

I would like to check answers against actual implementation facts and relationships instead of depending mainly on semantic similarity.

I would also collect answers from developers who were not involved in building the system.

This would help me understand how well it performs with different explanation styles, unfamiliar projects and stronger adversarial answers.

My priority would be improving answer verification before adding more features.

## 15. Conclusion

My goal was to build an interviewer that produces understandable and reproducible decisions using actual project evidence.

The system is not perfect and cannot always determine authorship.

However, it can collect repository evidence, generate implementation-specific questions, evaluate answers locally and produce reports that explain its decisions.

When the available evidence is insufficient, I prefer an Inconclusive result rather than making an unsupported accusation.
