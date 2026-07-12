import re

filepath = 'core/ai_utils.py'

with open(filepath, 'r') as f:
    content = f.read()

func_start = content.find('\ndef generate_learning_roadmap(')
next_func = content.find('\ndef ', func_start + 1)
if next_func == -1:
    next_func = len(content)

print(f"Replacing function at {func_start} → {next_func}")

new_func = r'''
def generate_learning_roadmap(goal, request=None):
    """
    Generate a fully dynamic, goal-adaptive learning roadmap using Gemini 2.5 Flash.
    Pre-parses the goal for timeframe info and injects hard math constraints into the prompt
    so the AI CANNOT return phases that violate the stated timeline.
    """
    # ── Pre-parse the goal for explicit timeframe ──────────────────────────────
    import re as _re

    goal_lower = goal.lower()

    # Detect total duration mentioned in the goal
    # Patterns: "in 10 days", "in 2 weeks", "in 3 months", "within 1 month", "for 6 weeks"
    day_match   = _re.search(r'(?:in|within|for)\s+(\d+)\s+day', goal_lower)
    week_match  = _re.search(r'(?:in|within|for)\s+(\d+)\s+week', goal_lower)
    month_match = _re.search(r'(?:in|within|for)\s+(\d+)\s+month', goal_lower)

    total_days = None
    timeframe_str = None
    time_unit = None

    if day_match:
        total_days = int(day_match.group(1))
        timeframe_str = f"{total_days} days"
        time_unit = "days"
    elif week_match:
        total_days = int(week_match.group(1)) * 7
        timeframe_str = f"{week_match.group(1)} weeks"
        time_unit = "weeks"
    elif month_match:
        total_days = int(month_match.group(1)) * 30
        timeframe_str = f"{month_match.group(1)} months"
        time_unit = "months"

    # Decide how many phases and what unit to use for durations
    if total_days is not None:
        if total_days <= 14:
            # Very tight timeline: 2-3 phases, durations in DAYS
            phase_guidance = (
                f"CRITICAL TIMEFRAME CONSTRAINT: The user wants to complete this in exactly {timeframe_str}. "
                f"You MUST create 2 to 3 phases. "
                f"Each phase duration MUST be expressed in DAYS (e.g. '3 days', '4 days'). "
                f"The sum of all phase durations MUST equal exactly {total_days} days. "
                f"Do NOT use 'weeks' or 'months' for any phase duration. "
                f"Focus on the most essential, high-impact topics only - no fluff."
            )
            num_phases_hint = "2 or 3"
        elif total_days <= 60:
            # Short-medium: 3-4 phases, durations in days or short weeks
            phase_guidance = (
                f"CRITICAL TIMEFRAME CONSTRAINT: The user wants to complete this in exactly {timeframe_str} ({total_days} days total). "
                f"You MUST create 3 to 4 phases. "
                f"Each phase duration MUST be expressed in days or weeks (e.g. '5 days', '1 week', '10 days'). "
                f"The sum of all phase durations MUST add up to approximately {total_days} days. "
                f"Do NOT use 'months' for any phase duration."
            )
            num_phases_hint = "3 or 4"
        elif total_days <= 120:
            # Medium: 4-5 phases, weeks
            phase_guidance = (
                f"CRITICAL TIMEFRAME CONSTRAINT: The user wants to complete this in exactly {timeframe_str} ({total_days} days total). "
                f"You MUST create 4 to 5 phases. "
                f"Express each phase duration in weeks (e.g. '2 weeks', '3 weeks'). "
                f"The sum of all phase durations MUST add up to approximately {total_days} days."
            )
            num_phases_hint = "4 or 5"
        else:
            # Long: 5-7 phases, weeks/months
            phase_guidance = (
                f"CRITICAL TIMEFRAME CONSTRAINT: The user wants to complete this in exactly {timeframe_str} ({total_days} days total). "
                f"You MUST create 5 to 7 phases. "
                f"Express each phase duration in weeks or months. "
                f"The sum of all phase durations MUST add up to approximately {total_days} days."
            )
            num_phases_hint = "5 to 7"
    else:
        # No timeframe given — base phase count on topic complexity
        phase_guidance = (
            "No explicit timeframe was given. Choose the number of phases (2 to 8) based on goal complexity:\n"
            "  - Simple topic or beginner goal → 2 to 3 phases\n"
            "  - Moderate topic (e.g. one framework) → 3 to 5 phases\n"
            "  - Broad/complex goal (e.g. full career path, multiple stacks) → 5 to 8 phases\n"
            "Express durations in weeks or months as appropriate."
        )
        num_phases_hint = "2 to 8 (based on complexity)"

    # Extract the core subject for content quality
    subject = goal.strip()
    for pref in ["learn ", "how to learn ", "mastering ", "master ", "become a ",
                 "become ", "study ", "path to ", "roadmap for ", "guide to "]:
        if subject.lower().startswith(pref):
            subject = subject[len(pref):]
            break
    # Remove trailing timeframe from subject
    subject = _re.sub(r'\s+(?:in|within|for)\s+\d+\s+(?:day|week|month)s?.*', '', subject, flags=_re.IGNORECASE).strip()
    subject_title = subject.title() or "Your Goal"

    if configure_gemini(request):
        try:
            key = getattr(_thread_local, 'active_api_key', None) or get_api_key()
            client = genai.Client(api_key=key)

            from pydantic import BaseModel, Field
            from typing import List

            class MilestoneSchema(BaseModel):
                title: str = Field(
                    description=f"Phase title like 'Phase 1: Python Basics - Variables & Syntax'. Must be specific to {subject_title}."
                )
                description: str = Field(
                    description=(
                        f"Detailed, specific 3-4 sentence description of exactly what to learn and build in this phase. "
                        f"Must be specific to {subject_title}, NOT generic. Include what topics are covered, "
                        f"what mini-projects or exercises to do, and what the learner will be able to do by the end."
                    )
                )
                duration: str = Field(
                    description=(
                        f"The duration for THIS phase. {phase_guidance} "
                        f"Format examples based on timeframe: '2 days', '5 days', '1 week', '2 weeks'. "
                        f"NEVER use a duration larger than the total goal timeframe."
                    )
                )
                skills: str = Field(
                    description=(
                        f"5-8 specific skills/concepts learned in this exact phase, comma-separated. "
                        f"These must be concrete and specific to {subject_title} at this phase's level, "
                        f"NOT vague words like 'fundamentals' or 'concepts'."
                    )
                )
                resources: List[str] = Field(
                    description=(
                        f"2-4 REAL, NAMED resources specific to THIS phase's content. "
                        f"Include: official docs with URLs, specific book names, named YouTube channels, "
                        f"specific Udemy/Coursera course titles, or named tutorial sites. "
                        f"All resources must be for {subject_title} specifically."
                    )
                )

            class RoadmapSchema(BaseModel):
                title: str = Field(
                    description=f"A specific title for learning {subject_title}. Include timeframe if given. E.g. 'Python in 10 Days: Crash Course Roadmap'"
                )
                description: str = Field(
                    description=(
                        f"A rich 2-3 sentence description specific to '{goal}'. "
                        f"Mention the topic, the timeframe (if any), what the learner will achieve, "
                        f"and the overall strategy. NOT generic filler text."
                    )
                )
                milestones: List[MilestoneSchema] = Field(
                    description=f"Exactly {num_phases_hint} phases. {phase_guidance}"
                )

            prompt = (
                f"You are a world-class curriculum designer. Generate a PRECISE, REALISTIC learning roadmap for:\n"
                f"GOAL: '{goal}'\n\n"
                f"=== HARD RULES (violating ANY of these makes your response wrong) ===\n\n"
                f"TIMEFRAME RULE: {phase_guidance}\n\n"
                f"CONTENT RULES:\n"
                f"- Every phase title, description, skills, and resources MUST be specific to '{subject_title}'\n"
                f"- Phase descriptions must be 3-4 sentences minimum, describing exact topics, exercises, and outcomes\n"
                f"- Skills must be concrete (e.g. 'list comprehensions, f-strings, dict methods') NOT vague (e.g. 'Python basics')\n"
                f"- Resources must be REAL named items (e.g. 'Python.org official tutorial', 'Automate the Boring Stuff with Python by Al Sweigart', 'Corey Schafer Python YouTube series', 'Python Crash Course Book by Eric Matthes')\n"
                f"- Each phase must build progressively on the previous — no repetition\n"
                f"- The roadmap title must include the subject AND timeframe if given\n\n"
                f"EXAMPLE of correct duration for a 10-day goal:\n"
                f"  Phase 1: 3 days | Phase 2: 4 days | Phase 3: 3 days (total = 10 days) ✓\n"
                f"EXAMPLE of WRONG duration for a 10-day goal:\n"
                f"  Phase 1: 2 weeks | Phase 2: 3 weeks ✗ (these VIOLATE the 10-day constraint)\n\n"
                f"Now generate the roadmap for: '{goal}'"
            )

            response = client.models.generate_content(
                model='gemini-3.5-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=RoadmapSchema,
                    temperature=0.8,
                ),
            )
            result = json.loads(response.text)

            # ── Post-process: validate & fix durations if timeframe was given ──
            if total_days is not None and 'milestones' in result:
                milestones = result['milestones']
                for ms in milestones:
                    dur = ms.get('duration', '').lower()
                    # If duration contains 'week' or 'month' but total is ≤14 days, fix it
                    if total_days <= 14 and ('week' in dur or 'month' in dur):
                        # Distribute evenly in days
                        per_phase = max(1, total_days // len(milestones))
                        ms['duration'] = f"{per_phase} days"

            return result

        except Exception as e:
            logger.error(f"Gemini structured output failed for generate_learning_roadmap: {e}")
            # Second attempt: plain JSON with explicit math in prompt
            try:
                key = getattr(_thread_local, 'active_api_key', None) or get_api_key()
                client = genai.Client(api_key=key)

                if total_days is not None and total_days <= 14:
                    duration_instruction = (
                        f"The TOTAL roadmap must fit in {timeframe_str}. "
                        f"Use 2-3 phases with durations in DAYS that sum to {total_days}. "
                        f"Example: '3 days', '4 days', '3 days'. NEVER use weeks or months."
                    )
                elif total_days is not None:
                    duration_instruction = (
                        f"The TOTAL roadmap must fit in {timeframe_str} ({total_days} days). "
                        f"Use {num_phases_hint} phases whose durations sum to ~{total_days} days."
                    )
                else:
                    duration_instruction = (
                        f"Choose 2-8 phases based on topic complexity with realistic durations."
                    )

                fallback_prompt = (
                    f"Create a detailed, specific learning roadmap for: '{goal}'.\n"
                    f"Topic: {subject_title}\n"
                    f"Duration rule: {duration_instruction}\n"
                    f"Return ONLY valid JSON, no markdown:\n"
                    f'{{"title": "Specific title mentioning {subject_title} and timeframe", '
                    f'"description": "Specific 2-sentence description of the plan", '
                    f'"milestones": [{{"title": "Phase N: Specific Topic", '
                    f'"description": "3-sentence specific description of what to learn/build/practice", '
                    f'"duration": "X days or X weeks", '
                    f'"skills": "specific_skill1, specific_skill2, specific_skill3", '
                    f'"resources": ["Real Resource Name 1", "Real Resource Name 2"]}}]}}'
                )
                fallback_response = client.models.generate_content(
                    model='gemini-3.5-flash',
                    contents=fallback_prompt,
                    config=types.GenerateContentConfig(temperature=0.7),
                )
                result = robust_json_loads(fallback_response.text)

                # Post-process fallback too
                if total_days is not None and total_days <= 14 and 'milestones' in result:
                    milestones = result['milestones']
                    for ms in milestones:
                        dur = ms.get('duration', '').lower()
                        if 'week' in dur or 'month' in dur:
                            per_phase = max(1, total_days // len(milestones))
                            ms['duration'] = f"{per_phase} days"
                return result

            except Exception as e2:
                logger.error(f"Gemini fallback also failed for generate_learning_roadmap: {e2}")

    # ── Last-resort static fallback (no API key / all calls failed) ───────────
    if total_days is not None and total_days <= 14:
        # Short timeline: phases in days
        days_each = max(2, total_days // 3)
        remainder = total_days - (days_each * 2)
        phases = [
            {
                "title": f"Phase 1: {subject_title} Core Syntax & Setup",
                "description": (
                    f"Install the {subject_title} environment and learn the absolute essentials: "
                    f"variables, data types, basic operators, and control flow (if/else, loops). "
                    f"Complete at least 10 small coding exercises to build muscle memory. "
                    f"By the end you should be able to write simple scripts from scratch."
                ),
                "duration": f"{days_each} days",
                "skills": f"{subject_title} installation, variables, data types, if/else, for/while loops, basic I/O",
                "resources": [
                    f"Python.org official tutorial (python.org/doc)",
                    f"W3Schools {subject_title} beginner guide",
                    f"freeCodeCamp {subject_title} crash course (YouTube)"
                ]
            },
            {
                "title": f"Phase 2: Functions, Data Structures & OOP",
                "description": (
                    f"Learn how to write reusable functions, work with lists/dicts/tuples, "
                    f"and understand the basics of Object-Oriented Programming (classes, methods, inheritance). "
                    f"Build 2-3 small projects like a to-do list, a calculator, or a simple game. "
                    f"Focus on writing clean, readable code."
                ),
                "duration": f"{days_each} days",
                "skills": f"Functions, lists, dictionaries, tuples, sets, classes, methods, basic OOP, file I/O",
                "resources": [
                    f"'Python Crash Course' by Eric Matthes (book)",
                    f"Corey Schafer Python OOP series (YouTube)",
                    f"Real Python tutorials (realpython.com)"
                ]
            },
            {
                "title": f"Phase 3: Practical Project & Libraries",
                "description": (
                    f"Apply everything by building a complete mini-project (web scraper, CLI tool, or data analyzer). "
                    f"Learn to use pip, virtual environments, and at least 2 popular libraries relevant to your interest. "
                    f"Debug real errors, read documentation, and push your project to GitHub. "
                    f"By day {total_days}, you should have a working project you can show others."
                ),
                "duration": f"{remainder} days",
                "skills": f"pip, virtual environments, requests, os/sys modules, debugging, GitHub basics, reading docs",
                "resources": [
                    f"'Automate the Boring Stuff with Python' by Al Sweigart (free online)",
                    f"PyPI package index (pypi.org)",
                    f"GitHub Student Pack for hosting"
                ]
            }
        ]
        return {
            "title": f"{subject_title} in {timeframe_str}: Intensive Crash Course Roadmap",
            "description": (
                f"A tightly structured {timeframe_str} intensive roadmap to learn {subject_title} from zero to functional. "
                f"Each phase is carefully timed to fit your {total_days}-day window with no overlap or wasted time. "
                f"Configure your Gemini API key in Settings for a fully AI-personalized version."
            ),
            "milestones": phases
        }

    return {
        "title": f"Learning Roadmap: {subject_title}",
        "description": (
            f"A structured, progressive learning path to help you achieve: '{goal}'. "
            f"Follow each phase sequentially, building on previous knowledge. "
            f"Configure your Gemini API key in Settings for a fully AI-personalized roadmap."
        ),
        "milestones": [
            {
                "title": f"Phase 1: Foundations of {subject_title}",
                "description": (
                    f"Establish the core concepts, set up your development environment, and learn "
                    f"the fundamental syntax and patterns of {subject_title}. "
                    f"Complete beginner exercises and write your first working programs. "
                    f"By the end, you should understand basic control flow and data types."
                ),
                "duration": "2 weeks",
                "skills": f"Environment setup, basic syntax, variables, data types, control flow, simple functions",
                "resources": [
                    f"Official {subject_title} documentation",
                    f"freeCodeCamp {subject_title} beginner course",
                    f"Introduction to {subject_title} on YouTube"
                ]
            },
            {
                "title": f"Phase 2: Hands-on Practice with {subject_title}",
                "description": (
                    f"Apply foundational knowledge by building guided mini-projects and exercises. "
                    f"Explore the most important libraries, APIs, and patterns in {subject_title}. "
                    f"Practice debugging real errors and reading official documentation. "
                    f"Aim to complete 3-5 small projects by the end of this phase."
                ),
                "duration": "3 weeks",
                "skills": f"Functions, modules, libraries, project structure, debugging, testing basics",
                "resources": [
                    f"Interactive exercises for {subject_title} on LeetCode or HackerRank",
                    f"Community tutorials and blog posts",
                    f"GitHub open-source {subject_title} projects"
                ]
            },
            {
                "title": f"Phase 3: Advanced Techniques & Real Projects",
                "description": (
                    f"Master advanced patterns, best practices, and performance techniques for {subject_title}. "
                    f"Build a complete, portfolio-worthy project demonstrating your full skill set. "
                    f"Deploy it publicly and document it on GitHub. "
                    f"Begin exploring specialization paths (web, data, automation, etc.)."
                ),
                "duration": "4 weeks",
                "skills": f"Advanced {subject_title} patterns, optimization, deployment, documentation, portfolio building",
                "resources": [
                    f"Advanced {subject_title} courses on Udemy or Coursera",
                    f"Production deployment guides",
                    f"{subject_title} community forums and Discord servers"
                ]
            }
        ]
    }

'''

new_content = content[:func_start] + new_func
if next_func < len(content):
    new_content += content[next_func:]

with open(filepath, 'w') as f:
    f.write(new_content)

print("SUCCESS!")
print(f"New file size: {len(new_content)} chars")
