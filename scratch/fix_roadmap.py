import re

filepath = 'core/ai_utils.py'

with open(filepath, 'r') as f:
    content = f.read()

# Find the function start
func_start = content.find('\ndef generate_learning_roadmap(')
if func_start == -1:
    print("ERROR: Could not find function!")
    exit(1)

# Find the next function definition after this one
next_func = content.find('\ndef ', func_start + 1)
if next_func == -1:
    next_func = len(content)

print(f"Function found at: {func_start}")
print(f"Function ends at: {next_func}")
print(f"Function length: {next_func - func_start} chars")

new_func = '''
def generate_learning_roadmap(goal, request=None):
    """
    Generate a fully dynamic, goal-adaptive step-by-step learning roadmap using Gemini 2.5 Flash.
    The number of phases, durations, skills, and resources are all dynamically tailored to the goal.
    Returns: {
      'title': '...',
      'description': '...',
      'milestones': [{'title': '...', 'description': '...', 'duration': '...', 'skills': '...', 'resources': ['...']}]
    }
    """
    if configure_gemini(request):
        try:
            key = getattr(_thread_local, 'active_api_key', None) or get_api_key()
            client = genai.Client(api_key=key)

            from pydantic import BaseModel, Field
            from typing import List

            class MilestoneSchema(BaseModel):
                title: str = Field(description="The phase title, e.g. 'Phase 1: Foundations of Python' or 'Phase 3: Advanced API Design'")
                description: str = Field(description="Detailed, specific overview of what to learn and build in this phase - at least 2 sentences")
                duration: str = Field(description="Realistic duration for this specific phase, e.g. '3 days', '1 week', '2 weeks', '1 month'")
                skills: str = Field(description="Specific, relevant skills acquired in this phase, comma-separated")
                resources: List[str] = Field(description="List of 2-4 REAL, specific learning resources, official docs, books, or platforms relevant to this exact phase")

            class RoadmapSchema(BaseModel):
                title: str = Field(description="A unique, specific title for this roadmap based on the exact goal")
                description: str = Field(description="A rich, specific 2-3 sentence description of what this roadmap covers and who it is for")
                milestones: List[MilestoneSchema] = Field(description="Dynamically sized list of phases - vary count based on goal complexity (2-8 phases)")

            prompt = (
                f"You are an expert curriculum designer and career coach. Create a HIGHLY CUSTOMIZED, realistic learning roadmap for this specific goal: '{goal}'.\\n\\n"
                f"MANDATORY REQUIREMENTS - You MUST follow ALL of these:\\n"
                f"1. DEEPLY ANALYZE the goal: consider the topic, implied complexity, any mentioned timeframe, domain, and skill level required.\\n"
                f"2. DYNAMICALLY CHOOSE the number of phases based on goal complexity:\\n"
                f"   - Very simple/short goals (e.g. 'learn HTML basics in 1 week') → 2-3 phases\\n"
                f"   - Medium complexity (e.g. 'learn Django in 3 months') → 4-5 phases\\n"
                f"   - Broad/complex goals (e.g. 'become a full-stack ML engineer') → 6-8 phases\\n"
                f"3. VARY phase durations dynamically (can be '3 days', '1 week', '2 weeks', '1 month', '2 months') based on actual content volume.\\n"
                f"4. Generate SPECIFIC skills for this EXACT topic - not generic placeholders like 'fundamentals'.\\n"
                f"5. Include REAL resources: official documentation URLs, specific book titles, named YouTube channels, Udemy/Coursera course names.\\n"
                f"6. Title and description must be UNIQUELY crafted for '{goal}' - not a copy-paste template.\\n"
                f"7. Each phase must have PROGRESSIVELY ADVANCED content building logically on the previous.\\n"
                f"8. If a timeframe is mentioned in the goal, distribute phases to fit within that timeline.\\n"
                f"9. If the goal mentions a specific tech stack or language, all resources must be for THAT specific technology.\\n\\n"
                f"Goal: '{goal}'"
            )

            response = client.models.generate_content(
                model='gemini-3.5-flash',
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=RoadmapSchema,
                    temperature=1.0,
                ),
            )
            return json.loads(response.text)

        except Exception as e:
            logger.error(f"Gemini structured output failed for generate_learning_roadmap: {e}")
            # Second attempt: plain JSON prompt (no structured output schema)
            try:
                key = getattr(_thread_local, 'active_api_key', None) or get_api_key()
                client = genai.Client(api_key=key)
                fallback_prompt = (
                    f"Create a detailed, customized learning roadmap for: '{goal}'.\\n"
                    f"Requirements:\\n"
                    f"- Choose 2 to 8 phases based on the complexity of the goal\\n"
                    f"- Make all content specific and relevant to this exact goal\\n"
                    f"- Vary durations realistically per phase\\n"
                    f"- Include real, named resources\\n"
                    f"Return ONLY valid JSON (no markdown, no backticks) in exactly this structure:\\n"
                    f'{"{"}"title": "Specific roadmap title", "description": "Rich 2-sentence description", "milestones": ['
                    f'{"{"}"title": "Phase N: Topic", "description": "What to learn and build", "duration": "X weeks", '
                    f'"skills": "skill1, skill2, skill3", "resources": ["Real Resource 1", "Real Resource 2"]{"}"}'
                    f']{"}"}'
                )
                fallback_response = client.models.generate_content(
                    model='gemini-3.5-flash',
                    contents=fallback_prompt,
                    config=types.GenerateContentConfig(temperature=0.9),
                )
                return robust_json_loads(fallback_response.text)
            except Exception as e2:
                logger.error(f"Gemini fallback also failed for generate_learning_roadmap: {e2}")

    # Last-resort static fallback (only reached if ALL Gemini calls fail / no API key)
    import re as _re
    subject = goal.strip()
    for pref in ["learn ", "how to learn ", "mastering ", "master ", "become a ", "become ",
                 "study ", "path to ", "roadmap for ", "guide to "]:
        if subject.lower().startswith(pref):
            subject = subject[len(pref):]
            break
    duration_match = _re.search(r\'(?:in|for|within)\\s+(\\d+\\s+(?:month|week|day)s?)\', goal.lower())
    subject_title = subject.strip().title() or "Your Goal"

    return {
        "title": f"Learning Roadmap: {subject_title}",
        "description": (
            f"A structured, progressive learning path tailored to help you achieve: \\'{goal}\\'. "
            f"Follow each phase sequentially, building on previous knowledge. "
            f"Configure your Gemini API key in Settings for a fully AI-personalized roadmap."
        ),
        "milestones": [
            {
                "title": f"Phase 1: Foundations of {subject_title}",
                "description": (
                    f"Establish the core concepts, set up your development environment, and understand "
                    f"the fundamental principles underpinning {subject_title}. Start with official documentation "
                    f"and beginner-friendly tutorials to build confidence."
                ),
                "duration": "2 weeks",
                "skills": f"Core {subject_title} concepts, environment setup, basic patterns, tooling",
                "resources": [
                    f"Official {subject_title} documentation",
                    f"freeCodeCamp {subject_title} beginner course",
                    f"Introduction to {subject_title} on YouTube"
                ]
            },
            {
                "title": f"Phase 2: Hands-on Practice with {subject_title}",
                "description": (
                    f"Apply foundational knowledge through guided exercises and mini-projects. "
                    f"Explore the most important features and APIs of {subject_title}, and develop "
                    f"problem-solving skills through real-world scenarios."
                ),
                "duration": "3 weeks",
                "skills": f"Practical {subject_title} usage, project structure, debugging, testing",
                "resources": [
                    f"Interactive {subject_title} exercises on LeetCode or HackerRank",
                    f"Community tutorials and blog posts",
                    f"GitHub open-source {subject_title} projects"
                ]
            },
            {
                "title": f"Phase 3: Advanced Techniques & Real Projects",
                "description": (
                    f"Master advanced patterns, best practices, and performance optimization for {subject_title}. "
                    f"Build a complete, portfolio-worthy project that demonstrates your full capabilities "
                    f"and deploy it to a production environment."
                ),
                "duration": "4 weeks",
                "skills": f"Advanced {subject_title} patterns, optimization, deployment, portfolio building",
                "resources": [
                    f"Advanced {subject_title} courses on Udemy or Coursera",
                    f"Production deployment guides for {subject_title}",
                    f"{subject_title} community forums and Discord servers"
                ]
            }
        ]
    }

'''

# Replace the old function with the new one
new_content = content[:func_start] + new_func
if next_func < len(content):
    new_content += content[next_func:]

with open(filepath, 'w') as f:
    f.write(new_content)

print("SUCCESS: Function replaced!")
print(f"New file length: {len(new_content)} chars")
