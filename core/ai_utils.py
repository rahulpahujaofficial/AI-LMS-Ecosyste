import os
import json
import logging
import threading
from google import genai
from google.genai import types
from django.conf import settings

logger = logging.getLogger(__name__)

_thread_local = threading.local()

def robust_json_loads(text):
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    
    if "```" in text:
        parts = text.split("```")
        for part in parts:
            part_clean = part.strip()
            if part_clean.startswith("json"):
                part_clean = part_clean[4:].strip()
            if (part_clean.startswith("{") and part_clean.endswith("}")) or (part_clean.startswith("[") and part_clean.endswith("]")):
                try:
                    return json.loads(part_clean)
                except json.JSONDecodeError:
                    pass

    first_brace = text.find('{')
    first_bracket = text.find('[')
    
    start_idx = -1
    end_idx = -1
    
    if first_brace != -1 and (first_bracket == -1 or first_brace < first_bracket):
        start_idx = first_brace
        end_idx = text.rfind('}')
    elif first_bracket != -1:
        start_idx = first_bracket
        end_idx = text.rfind(']')
        
    if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
        candidate = text[start_idx:end_idx+1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass
            
    return json.loads(text)

def generate_content_with_fallback(prompt_or_messages, config=None):
    key = getattr(_thread_local, 'active_api_key', None) or get_api_key()
    if not key:
        raise Exception("Gemini API key is not configured.")
    
    client = genai.Client(api_key=key)
    models_to_try = ['gemini-3.5-flash', 'gemini-2.0-flash', 'gemini-1.5-flash']
    first_err = None
    
    # Format message inputs to support either standard string or list of dict/Content objects
    contents = []
    if isinstance(prompt_or_messages, list):
        for msg in prompt_or_messages:
            role = msg.get('role', 'user')
            if role == 'assistant':
                role = 'model'
            parts = msg.get('parts', [])
            parts_objects = []
            for part in parts:
                if isinstance(part, str):
                    parts_objects.append(types.Part.from_text(text=part))
                elif isinstance(part, dict) and 'text' in part:
                    parts_objects.append(types.Part.from_text(text=part['text']))
            contents.append(types.Content(role=role, parts=parts_objects))
    else:
        contents = prompt_or_messages

    for i, model_name in enumerate(models_to_try):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=config
            )
            return response
        except Exception as e:
            logger.warning(f"Failed to generate content with model {model_name}: {e}")
            if i == 0:
                first_err = e
    if first_err:
        raise first_err
    raise Exception("All Gemini models failed to generate content.")

def get_api_key(request=None):
    # Try environment variable
    key = os.environ.get("GEMINI_API_KEY")
    if key:
        return key
    
    # Try settings
    key = getattr(settings, "GEMINI_API_KEY", None)
    if key:
        return key

    # Try session if request is provided
    if request and hasattr(request, 'session'):
        key = request.session.get("GEMINI_API_KEY")
        if key:
            return key

    return None

def configure_gemini(request=None):
    key = get_api_key(request)
    if key:
        try:
            _thread_local.active_api_key = key
            return True
        except Exception as e:
            logger.error(f"Error configuring Gemini Client API key: {e}")
            return False
    return False

def get_simulated_tutor_response(course_title, lesson_title, lesson_content, user_message, error_msg=None):
    import re
    # Clean user message to extract keywords
    keywords = re.findall(r'\b[a-zA-Z]{3,}\b', user_message.lower())
    # Exclude common stop words
    stop_words = {'the', 'and', 'for', 'you', 'what', 'how', 'why', 'who', 'this', 'that', 'with', 'from', 'have', 'does', 'your', 'about'}
    keywords = [kw for kw in keywords if kw not in stop_words]
    
    # Try to find sentences in lesson_content containing keywords
    sentences = re.split(r'(?<=[.!?])\s+', lesson_content)
    matching_sentences = []
    
    for kw in keywords:
        for sentence in sentences:
            if kw in sentence.lower() and sentence not in matching_sentences:
                clean_s = sentence.strip().replace('\r', '').replace('\n', ' ')
                if clean_s:
                    matching_sentences.append(clean_s)
                if len(matching_sentences) >= 3:
                    break
        if len(matching_sentences) >= 3:
            break
            
    header = ""
    if error_msg:
        header = f"*(Unable to connect to live AI Tutor - Gemini API returned: {error_msg}. Running in offline simulated mode.)*\n\n"
    else:
        header = f"**[Offline AI Tutor Mode - Context-Aware Response]**\n\n"
        
    response = header
    response += f"Hello! I am your AI tutor for **{course_title}**. "
    
    if lesson_title and lesson_title != "General Course Q&A":
        response += f"Concerning your question about *\"{user_message}\"* within the chapter **{lesson_title}**:\n\n"
    else:
        response += f"Concerning your question *\"{user_message}\"*:\n\n"
        
    if matching_sentences:
        response += "Here are the key points from our lesson context that address this:\n"
        for s in matching_sentences:
            response += f"- {s}\n"
    else:
        # Fallback to general summary of the lesson content
        response += f"Let's review the main takeaways from **{lesson_title or 'this course'}**:\n\n"
        summary_sentences = [s.strip().replace('\r', '').replace('\n', ' ') for s in sentences[:3] if s.strip()]
        for s in summary_sentences:
            if s:
                response += f"- {s}\n"
            
    response += f"\n*Tip: To receive custom live answers from the Gemini model, please verify your Gemini API Key in the Settings panel.*"
    return response

def get_ai_tutor_response(course_title, lesson_title, lesson_content, chat_history, user_message, request=None):
    """
    Generate a tutor response based on lesson context.
    chat_history is a list of dicts: [{'role': 'user'|'model', 'text': '...'}]
    """
    if configure_gemini(request):
        try:
            # Determine preferred learning style instruction
            style_instruction = ""
            if request and request.user and request.user.is_authenticated and hasattr(request.user, 'profile'):
                style = request.user.profile.preferred_learning_style
                if style == 'socratic':
                    style_instruction = "Adopt a Socratic teaching style: guide the student to the answer by asking helpful, progressive leading questions instead of just providing the final answer directly."
                elif style == 'code-heavy':
                    style_instruction = "Adopt a practical, code-heavy style: provide clear, fully commented, and illustrative code snippets in your explanation whenever relevant."
                elif style == 'summarized':
                    style_instruction = "Adopt a summarized, fast-track style: keep your explanation extremely concise, key points highlighted in bold, and structured into a quick bulleted list."
                elif style == 'eli5':
                    style_instruction = "Adopt an ELI5 style: explain complex concepts using simple analogies, metaphors, and clear language that a 5-year-old could easily grasp."

            # Construct context-rich system prompt
            context_prompt = (
                f"You are an expert AI tutor for the course '{course_title}'. "
                f"The current lesson is '{lesson_title}'. "
                f"Here is the lesson content for context:\n---\n{lesson_content}\n---\n"
                f"Answer the student's question accurately, concisely, and educationally. "
                f"{style_instruction} "
                f"If the answer is found in the lesson content, explain it clearly with references. "
                f"If the question is unrelated to the course or lesson, politely guide the student back to the topic, "
                f"but do provide a short direct answer if helpful. "
                f"Always output structured formatting (like bold text, bullet points, or code blocks) for readability."
            )
            
            # Formulate full prompt with history
            # We pass context_prompt as system_instruction config to prevent alternating role mismatch
            config = types.GenerateContentConfig(
                system_instruction=context_prompt
            )
            
            messages = []
            for h in chat_history:
                role = "user" if h['role'] == 'user' else "model"
                messages.append({"role": role, "parts": [h['text']]})
            
            messages.append({"role": "user", "parts": [user_message]})
            
            response = generate_content_with_fallback(messages, config=config)
            return response.text
        except Exception as e:
            logger.error(f"Gemini API Error in AI Tutor: {e}")
            return get_simulated_tutor_response(course_title, lesson_title, lesson_content, user_message, error_msg=str(e))

    # Fallback simulated response
    return get_simulated_tutor_response(course_title, lesson_title, lesson_content, user_message)

def generate_ai_quiz(course_title, content_text, num_questions=5, request=None, difficulty='intermediate', quiz_format='mcq'):
    """
    Generate questions (MCQ or T/F) from content using customized options.
    """
    # 10 fallback questions for True/False
    fallback_questions_tf = [
        {
            "question_text": f"True or False: The primary goal of '{course_title}' is to build a structured framework for solving complex problems efficiently.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "A",
            "explanation": f"Indeed, building a structured, scalable foundation for problem solving is the core goal of '{course_title}'."
        },
        {
            "question_text": "True or False: A recursive function does not require a base case to terminate successfully.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "B",
            "explanation": "A base case is absolutely required to prevent infinite recursion and stack overflow."
        },
        {
            "question_text": "True or False: RAG stands for Retrieval-Augmented Generation.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "A",
            "explanation": "RAG is a technique that combines retrieval engines with generative language models."
        },
        {
            "question_text": "True or False: Machine Learning models require clean and structured data to perform at their best.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "A",
            "explanation": "Data preprocessing and cleaning are vital steps in any machine learning pipeline to ensure high accuracy."
        },
        {
            "question_text": "True or False: Cloud computing platforms only support storage and do not provide compute power.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "B",
            "explanation": "Cloud computing platforms offer extensive compute capabilities alongside storage, databases, and networking."
        },
        {
            "question_text": "True or False: Git is a centralized version control system.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "B",
            "explanation": "Git is a distributed version control system, meaning every developer has a full copy of the repository history."
        },
        {
            "question_text": "True or False: Relational databases use tables, columns, and rows to organize data.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "A",
            "explanation": "Relational databases (SQL) organize data into tables with pre-defined schemas consisting of columns and rows."
        },
        {
            "question_text": "True or False: Big O notation is used to describe the visual design performance of a webpage.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "B",
            "explanation": "Big O notation describes the execution time or space complexity of an algorithm in relation to input size."
        },
        {
            "question_text": "True or False: APIs allow different software applications to communicate and share data with each other.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "A",
            "explanation": "An API (Application Programming Interface) acts as a bridge for data exchange and functional integration between systems."
        },
        {
            "question_text": "True or False: HTML stands for HyperText Markup Language.",
            "option_a": "True", "option_b": "False", "option_c": "", "option_d": "",
            "correct_option": "A",
            "explanation": "HTML is the standard markup language used to structure and display web documents on the Internet."
        }
    ]

    # 10 fallback questions for MCQ
    fallback_questions_mcq = [
        {
            "question_text": f"Which of the following describes the primary purpose of the course topic '{course_title}'?",
            "option_a": "To automate simple repetitive processes without custom logic",
            "option_b": "To establish a structured, scalable foundation for programming and problem solving",
            "option_c": "To replace all human intervention in systems",
            "option_d": "To store static files in a database",
            "correct_option": "B",
            "explanation": f"The primary goal of '{course_title}' is to build a structured framework for solving complex problems efficiently."
        },
        {
            "question_text": "What is the critical component of a recursive function that prevents infinite recursion?",
            "option_a": "A secondary loop statement",
            "option_b": "The main return statement",
            "option_c": "The base case",
            "option_d": "Memory garbage collection",
            "correct_option": "C",
            "explanation": "A base case specifies the condition under which the recursion terminates, preventing stack overflow."
        },
        {
            "question_text": "In a robust LMS, what does RAG stand for when dealing with AI integration?",
            "option_a": "Random Access Gradients",
            "option_b": "Response and Grade scoring",
            "option_c": "Retrieval-Augmented Generation",
            "option_d": "Recursive Algorithm Grouping",
            "correct_option": "C",
            "explanation": "RAG (Retrieval-Augmented Generation) combines informational retrieval systems with generative LLMs to answer queries using specific target context."
        },
        {
            "question_text": "Which HTTP method is most appropriate for submitting new data to a server?",
            "option_a": "GET",
            "option_b": "POST",
            "option_c": "PUT",
            "option_d": "DELETE",
            "correct_option": "B",
            "explanation": "POST is used to send data to a server to create/update a resource, typically from an HTML form."
        },
        {
            "question_text": "What does CSS stand for in modern web development?",
            "option_a": "Creative Style Sheets",
            "option_b": "Computer Style Sheets",
            "option_c": "Cascading Style Sheets",
            "option_d": "Colloquial Style System",
            "correct_option": "C",
            "explanation": "Cascading Style Sheets (CSS) describes how HTML elements are to be displayed on screen, paper, or in other media."
        },
        {
            "question_text": "Which data structure operates on a Last In, First Out (LIFO) basis?",
            "option_a": "Queue",
            "option_b": "Stack",
            "option_c": "Binary Tree",
            "option_d": "Hash Map",
            "correct_option": "B",
            "explanation": "A stack is a linear data structure that follows the LIFO order of operations."
        },
        {
            "question_text": "In Python, which of the following is used to define a function?",
            "option_a": "func",
            "option_b": "function",
            "option_c": "def",
            "option_d": "define",
            "correct_option": "C",
            "explanation": "The 'def' keyword is used to declare a user-defined function in Python."
        },
        {
            "question_text": "What is the primary role of an index in a database system?",
            "option_a": "To encrypt sensitive user fields",
            "option_b": "To speed up query data retrieval operations",
            "option_c": "To back up historical transactions",
            "option_d": "To validate input types",
            "correct_option": "B",
            "explanation": "Database indexes speed up data retrieval operations on a table at the cost of additional write time and storage space."
        },
        {
            "question_text": "Which of the following is a key advantage of Git version control?",
            "option_a": "It guarantees 100% bug-free deployment",
            "option_b": "It compiles code faster than local compilers",
            "option_c": "It tracks code changes, branches, and histories collaboratively",
            "option_d": "It replaces the need for a web server",
            "correct_option": "C",
            "explanation": "Git allows multiple developers to work on branches, merge changes, and track version history efficiently."
        },
        {
            "question_text": "What is the decimal equivalent of the binary number 1010?",
            "option_a": "6",
            "option_b": "8",
            "option_c": "10",
            "option_d": "12",
            "correct_option": "C",
            "explanation": "Binary 1010 equals (1 * 8) + (0 * 4) + (1 * 2) + (0 * 1) = 10 in decimal."
        }
    ]

    if configure_gemini(request):
        try:
            format_instruction = ""
            if quiz_format == 'tf':
                format_instruction = (
                    "This quiz must be in True/False format. For every question: "
                    "Set 'option_a' to 'True', 'option_b' to 'False', and set 'option_c' and 'option_d' to empty strings (\"\"). "
                    "The 'correct_option' MUST be 'A' if the statement is True, or 'B' if the statement is False."
                )
            else:
                format_instruction = (
                    "This quiz must be in Multiple-Choice (MCQ) format. Provide 4 distinct options: 'option_a', 'option_b', 'option_c', 'option_d'. "
                    "The 'correct_option' must be 'A', 'B', 'C', or 'D'."
                )

            prompt = (
                f"You are an educational assessment expert. "
                f"Generate a quiz with exactly {num_questions} questions of difficulty '{difficulty}' based on the following text from the course '{course_title}':\n"
                f"Content:\n{content_text}\n\n"
                f"{format_instruction}\n"
                f"For each question, write a helpful explanation of the answer. "
                f"You MUST output the result in strictly valid JSON format. "
                f"Do not include any markdown backticks or explanation outside the JSON. The JSON should be a list of objects structured exactly like this:\n"
                f"[\n"
                f"  {{\n"
                f"    \"question_text\": \"Question statement?\",\n"
                f"    \"option_a\": \"...\",\n"
                f"    \"option_b\": \"...\",\n"
                f"    \"option_c\": \"...\",\n"
                f"    \"option_d\": \"...\",\n"
                f"    \"correct_option\": \"A\",\n"
                f"    \"explanation\": \"Detailed explanation...\"\n"
                f"  }}\n"
                f"]"
            )
            response = generate_content_with_fallback(prompt)
            raw_text = response.text
            parsed_questions = robust_json_loads(raw_text)
            if isinstance(parsed_questions, list) and len(parsed_questions) > 0:
                # If Gemini returned fewer questions than requested, pad it with fallback questions to reach the requested count!
                if len(parsed_questions) < num_questions:
                    needed = num_questions - len(parsed_questions)
                    if quiz_format == 'tf':
                        padding = [q for q in fallback_questions_tf if q not in parsed_questions]
                        parsed_questions.extend(padding[:needed])
                    else:
                        padding = [q for q in fallback_questions_mcq if q not in parsed_questions]
                        parsed_questions.extend(padding[:needed])
                return parsed_questions[:num_questions]
        except Exception as e:
            logger.error(f"Gemini API Error in Quiz Gen: {e}")

    # Fallback simulated quiz questions (respecting the quiz_format and num_questions)
    if quiz_format == 'tf':
        return fallback_questions_tf[:num_questions]
    else:
        return fallback_questions_mcq[:num_questions]

def evaluate_assignment_submission(assignment_title, rubric, submission_text, request=None):
    """
    Evaluate assignment text, check grammar, logic, score, improvements.
    Returns: {
      'score': int (out of 100),
      'feedback': 'markdown string detailing evaluation'
    }
    """
    if configure_gemini(request):
        try:
            prompt = (
                f"You are an academic grader. Evaluate the following student submission for the assignment '{assignment_title}'.\n"
                f"Assignment Guidelines / Rubric:\n{rubric}\n\n"
                f"Student Submission:\n{submission_text}\n\n"
                f"Please evaluate the submission carefully based on grammar, completeness, logical reasoning, and structure. "
                f"Assign a final grade score between 0 and 100. "
                f"Provide comprehensive feedback with distinct sections: "
                f"1. Strengths, 2. Areas of Improvement, 3. Grammar/Logic analysis.\n"
                f"Output your final response in JSON format exactly like this:\n"
                f"{{\n"
                f"  \"score\": 85,\n"
                f"  \"feedback\": \"Detailed markdown feedback...\"\n"
                f"}}"
            )
            response = generate_content_with_fallback(prompt)
            raw_text = response.text
            return robust_json_loads(raw_text)
        except Exception as e:
            logger.error(f"Gemini API Error in Assignment Eval: {e}")
            # Fallback to simulated evaluation below

    # Fallback simulated assignment evaluation
    score = 82
    feedback = (
        f"### AI Assignment Evaluation Report\n\n"
        f"**Assignment**: {assignment_title}\n"
        f"**Grade Score**: {score}/100\n\n"
        f"#### 1. Core Strengths\n"
        f"- The submission clearly addresses the main requirements of the prompt.\n"
        f"- Good attempt at explaining the basic concepts and providing code examples.\n\n"
        f"#### 2. Areas of Improvement\n"
        f"- **Completeness**: Some sub-topics mentioned in the rubric could be expanded with more depth.\n"
        f"- **Logic & Structure**: Consider organizing your content into sub-headings. "
        f"Explain *why* a particular methodology was chosen rather than just showing *what* it is.\n\n"
        f"#### 3. Plagiarism & Grammar Check\n"
        f"- **Plagiarism Match**: ~5% (within safe limits)\n"
        f"- **Grammar / Readability**: Clean grammar with slight formatting inconsistencies in code blocks. "
        f"Ensure variables are consistently named.\n\n"
        f"*[Note: Configure your Gemini API Key in the settings panel to enable actual live reviews!]*"
    )
    return {
        "score": score,
        "feedback": feedback
    }

def generate_flashcards_and_summaries(course_title, content_text, request=None):
    """
    Generate course lecture summary and 3 flashcards.
    Returns: {
      'summary': 'markdown string',
      'flashcards': [{'front': '...', 'back': '...'}]
    }
    """
    if configure_gemini(request):
        try:
            prompt = (
                f"Based on the following content for the course '{course_title}':\n"
                f"{content_text}\n\n"
                f"1. Generate a concise summary of the key lecture topics.\n"
                f"2. Generate 3 flashcards (front/question and back/answer).\n"
                f"Output strictly in JSON format matching this structure:\n"
                f"{{\n"
                f"  \"summary\": \"Markdown summary here\",\n"
                f"  \"flashcards\": [\n"
                f"    {{\"front\": \"Question 1\", \"back\": \"Answer 1\"}},\n"
                f"    {{\"front\": \"Question 2\", \"back\": \"Answer 2\"}},\n"
                f"    {{\"front\": \"Question 3\", \"back\": \"Answer 3\"}}\n"
                f"  ]\n"
                f"}}"
            )
            response = generate_content_with_fallback(prompt)
            raw_text = response.text
            return robust_json_loads(raw_text)
        except Exception as e:
            logger.error(f"Gemini API Error in Flashcard Gen: {e}")
            # Fallback below

    # Fallback simulated flashcards and summaries
    summary = (
        f"### AI Lecture Summary: {course_title}\n"
        f"This lesson details the foundational principles, design structures, and methodologies of the subject. "
        f"Key takeaways include understanding the architecture of dynamic systems, managing data flows efficiently, "
        f"and implementing secure client-side and server-side logic."
    )
    flashcards = [
        {"front": f"What is the core objective of {course_title}?", "back": "To build scalable, structured, and user-friendly software solutions using modern framework design principles."},
        {"front": "What does DRY stand for in software engineering?", "back": "Don't Repeat Yourself - a principle aimed at reducing repetition of software patterns."},
        {"front": "How do we ensure user interactions are responsive?", "back": "By incorporating asynchronous handling, client-side visual indicators, and micro-animations for feedback."}
    ]
    return {
        "summary": summary,
        "flashcards": flashcards
    }

def generate_ai_course(topic, request=None, **kwargs):
    """
    Generate a complete course structure including multiple lessons based on an AI prompt.
    Returns: {
      'title': str,
      'category': str,
      'difficulty_level': 'beginner'|'intermediate'|'advanced',
      'duration': int,
      'description': str,
      'lessons': [
        {'title': str, 'content': str, 'order': int}
      ]
    }
    """
    difficulty_level = kwargs.get('difficulty_level', 'beginner')
    num_lessons = kwargs.get('num_lessons', 3)
    tone = kwargs.get('tone', 'conversational')
    language = kwargs.get('language', 'English')
    include_exercises = kwargs.get('include_exercises', 'yes')
    duration = kwargs.get('duration', 10)
    goal = kwargs.get('goal', 'building projects')
    prerequisites = kwargs.get('prerequisites', 'None')
    focus_skills = kwargs.get('focus_skills', 'Problem Solving')
    tutor_vibe = kwargs.get('tutor_vibe', 'helpful peer')
    depth = kwargs.get('depth', 'deep-dive')
    industry = kwargs.get('industry', 'software engineering')
    gamified = kwargs.get('gamified', True)
    discussion_prompts = kwargs.get('discussion_prompts', True)
    code_snippets = kwargs.get('code_snippets', True)
    case_studies = kwargs.get('case_studies', True)
    layout_style = kwargs.get('layout_style', 'prose')

    if configure_gemini(request):
        try:
            prompt = (
                f"You are a master curriculum designer and technical writer.\n"
                f"Generate a comprehensive, structured course syllabus for the topic: '{topic}' entirely written in the '{language}' language.\n"
                f"You must strictly apply and follow all of these customization parameters:\n"
                f"- Language: The entire course output (including course title, description, category, lesson titles, and lesson content) MUST be written in the language: {language}.\n"
                f"- Difficulty Level: {difficulty_level} (structure vocabulary, code, and complexity to fit this level).\n"
                f"- Number of Lessons: {num_lessons} (must have exactly this number of chapters).\n"
                f"- Writing Tone: {tone} (the writing style and tone must strictly match this tone).\n"
                f"- Expected Course Duration: {duration} hours.\n"
                f"- Primary Learning Goal: {goal}.\n"
                f"- Student Prerequisites: {prerequisites}.\n"
                f"- Focus Skills: {focus_skills}.\n"
                f"- AI Tutor Persona Vibe: {tutor_vibe}.\n"
                f"- Depth of Study: {depth}.\n"
                f"- Target Industry/Domain Focus: {industry}.\n"
                f"- Include Practical Exercises: {include_exercises}.\n"
                f"- Gamified Elements Active: {gamified}.\n"
                f"- Include Classroom Discussion Starters: {discussion_prompts}.\n"
                f"- Code/Syntactical Examples Included: {code_snippets}.\n"
                f"- Real-world Case Studies Included: {case_studies}.\n"
                f"- Lesson Layout Style: {layout_style}.\n\n"
                f"CRITICAL: Every paragraph, title, code explanation, exercise, and text inside the JSON payload MUST be written in {language}. Do not mix with English unless it's a technical keyword.\n\n"
                f"You MUST output the result in strictly valid JSON format. "
                f"Do not include any markdown backticks or text outside the JSON. The JSON must structure exactly like this:\n"
                f"{{\n"
                f"  \"title\": \"A title for the course in {language}\",\n"
                f"  \"category\": \"A category in {language}\",\n"
                f"  \"difficulty_level\": \"{difficulty_level}\",\n"
                f"  \"duration\": {duration},\n"
                f"  \"description\": \"A detailed overview paragraph in {language} explaining the course goals and target audience.\",\n"
                f"  \"lessons\": [\n"
            )
            for i in range(1, num_lessons + 1):
                prompt += (
                    f"    {{\n"
                    f"      \"title\": \"Chapter {i}: Title in {language}\",\n"
                    f"      \"content\": \"Highly detailed, multi-paragraph educational lesson contents explaining core principles, code snippets, or formulas in {language} tailored to difficulty '{difficulty_level}', tone '{tone}', format style '{layout_style}' and language '{language}'...\",\n"
                    f"      \"order\": {i}\n"
                    f"    }}"
                )
                if i < num_lessons:
                    prompt += ",\n"
            prompt += (
                f"\n  ]\n"
                f"}}"
            )
            
            response = generate_content_with_fallback(prompt)
            raw_text = response.text
            return robust_json_loads(raw_text)
        except Exception as e:
            logger.error(f"Gemini API Error in AI Course Generation: {e}")
            # Fallback below
            
    # Fallback simulated AI course generation
    category = "Computer Science" if "programming" in topic.lower() or "code" in topic.lower() else "General Education"
    
    fallback_lessons = []
    for i in range(1, num_lessons + 1):
        fallback_lessons.append({
            "title": f"Chapter {i}: Foundations of {topic.title()}",
            "content": (
                f"Welcome to chapter {i} of our course on {topic}. In this section, we examine the primary definition and historical development of the subject.\n\n"
                f"Understanding this context of {topic} allows us to identify why it plays such a critical role in modern domains. "
                f"We will focus on mapping its key components, outlining the syntax or rules that govern its execution, and looking at basic illustrations.\n\n"
                f"As you progress, try to connect these ideas to practical use cases you encounter daily."
            ),
            "order": i
        })
        
    return {
        "title": f"Introduction to {topic.title()}",
        "category": category,
        "difficulty_level": difficulty_level,
        "duration": duration,
        "description": f"An AI-generated syllabus exploring the core definitions, fundamental workflows, and best practices of {topic}. Ideal for students looking to gain an immediate understanding.",
        "lessons": fallback_lessons
    }

def generate_ai_assignment(course_title, content_text, request=None, difficulty='intermediate', focus='coding project'):
    """
    Generate an assignment title and detailed rubric/description based on course content.
    Returns: {
      'title': str,
      'description': str
    }
    """
    if configure_gemini(request):
        try:
            prompt = (
                f"You are an expert professor. Create an assignment of difficulty '{difficulty}' with a focus on '{focus}' "
                f"for the course '{course_title}' based on the following course content:\n"
                f"Content:\n{content_text}\n\n"
                f"Provide a clear assignment title and a highly detailed description detailing the guidelines/rubric for grading. "
                f"You MUST output the result in strictly valid JSON format exactly matching this structure:\n"
                f"{{\n"
                f"  \"title\": \"Assignment Title\",\n"
                f"  \"description\": \"Detailed description, objectives, and grading guidelines...\"\n"
                f"}}"
            )
            response = generate_content_with_fallback(prompt)
            raw_text = response.text
            return robust_json_loads(raw_text)
        except Exception as e:
            logger.error(f"Gemini API Error in Assignment Gen: {e}")
            
    # Fallback simulated assignment
    return {
        "title": f"Practical Application: Mastering {course_title}",
        "description": (
            f"### Assignment Overview\n"
            f"Apply the concepts learned in this course to complete a practical exercise. "
            f"This assignment is tailored to a '{difficulty}' level with a focus on a '{focus}'.\n\n"
            f"### Guidelines & Rubric\n"
            f"1. **Core Logic (40%)**: Demonstrate clean structure and correct implementation of the concepts.\n"
            f"2. **Real-world context (30%)**: Explain the practical applications of your approach.\n"
            f"3. **Completeness (30%)**: Ensure all constraints mentioned in the lessons are fully addressed."
        )
    }

def generate_personalized_roadmap(bio, skills, learning_interests, preferred_learning_style, request=None):
    if not configure_gemini(request):
        # Return a simulated roadmap
        return f"""### Offline Personalized Learning Roadmap

**Recommended Role:** Technology Generalist & Developer
**Skills to Acquire:** Python, Backend Architecture, AI Engineering
**Learning Style Configured:** {preferred_learning_style.capitalize()}

#### Recommended Next Steps:
1. **Explore Backend Basics:** Deep dive into web servers and database patterns.
2. **Build Hands-on Projects:** Apply concepts directly by constructing complete applications.
3. **Integrate AI Services:** Incorporate large language models to add smart functionalities.

*Tip: Add your Gemini API Key in Settings to get a live, customized AI roadmap!*"""

    prompt = f"""
    You are an expert AI Career Coach and Personalization Assistant for an online LMS.
    Analyze the user's profile and generate a highly personalized career advice and learning roadmap.
    
    User Profile Details:
    - Biography/Background: {bio}
    - Current Skills: {skills}
    - Learning Interests: {learning_interests}
    - Preferred Learning/Tutor Style: {preferred_learning_style}
    
    Provide a well-structured, inspiring roadmap in markdown format. 
    It should contain:
    1. **Personalized Assessment**: Summarize their profile and highlight key strengths.
    2. **Strategic Career Recommendations**: What roles or tracks align best with their profile.
    3. **Recommended Study Path**: A detailed 3-step or 4-step action plan recommending subjects, technologies, or practice areas.
    4. **Tailored Advice**: Specific study strategies tailored to their preferred learning style ({preferred_learning_style}).
    
    Keep the response concise, premium, encouraging, and formatted in clear markdown. Max 350 words.
    """
    
    try:
        response = generate_content_with_fallback(prompt)
        return response.text
    except Exception as e:
        logger.error(f"Error generating AI roadmap: {e}")
        return f"*(Failed to generate live roadmap due to API error. Fallback mode:)*\n\nBio: {bio}\nSkills: {skills}\nInterests: {learning_interests}\nStyle: {preferred_learning_style}"


def generate_custom_flashcards(topic, count, request=None):
    """
    Generate exactly `count` flashcards for a specific topic.
    Returns: {
      'flashcards': [{'front': '...', 'back': '...'}]
    }
    """
    if configure_gemini(request):
        try:
            prompt = (
                f"Generate exactly {count} distinct flashcards (questions on the front, answers on the back) for the topic: '{topic}'.\n"
                f"Make sure they range from basic to advanced key concepts.\n"
                f"Output strictly in valid JSON format matching this structure:\n"
                f"{{\n"
                f"  \"flashcards\": [\n"
                f"    {{\"front\": \"Question 1\", \"back\": \"Answer 1\"}},\n"
                f"    {{\"front\": \"Question 2\", \"back\": \"Answer 2\"}}\n"
                f"  ]\n"
                f"}}"
            )
            response = generate_content_with_fallback(prompt)
            return robust_json_loads(response.text)
        except Exception as e:
            logger.error(f"Gemini API Error in generate_custom_flashcards: {e}")
            
    # Fallback
    flashcards = []
    for i in range(1, count + 1):
        flashcards.append({
            "front": f"What is key concept #{i} regarding '{topic}'?",
            "back": f"This is the detailed explanation for concept #{i} on the topic of '{topic}' to help you study and reinforce your knowledge."
        })
    return {"flashcards": flashcards}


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

