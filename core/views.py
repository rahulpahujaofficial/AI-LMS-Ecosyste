import json
from django.shortcuts import render, redirect, get_object_or_404 as get_object_or_400
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib import messages
from django.http import JsonResponse
from django.utils import timezone
from django.db.models import Sum, Count, Avg
from django.views.decorators.csrf import csrf_exempt

from .models import (
    UserProfile, Course, Lesson, Enrollment, LessonProgress,
    Assignment, AssignmentSubmission, Quiz, Question, QuizAttempt,
    Flashcard, DiscussionPost, Comment, AIChatMessage, LessonComment,
    DailyQuestCompletion, UserRoadmap, UserRoadmapMilestone
)
from .ai_utils import (
    get_ai_tutor_response, generate_ai_quiz,
    evaluate_assignment_submission, generate_flashcards_and_summaries,
    generate_ai_course, generate_ai_assignment, generate_personalized_roadmap,
    generate_custom_flashcards, generate_learning_roadmap
)

# ----------------- Onboarding & Auth -----------------

def home(request):
    # Featured courses
    courses = Course.objects.all().order_by('-created_at')[:3]
    return render(request, 'core/home.html', {'courses': courses})


def register_user(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
        
    if request.method == 'POST':
        username = request.POST.get('username')
        email = request.POST.get('email')
        password = request.POST.get('password')
        role = request.POST.get('role', 'student')
        
        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists.")
            return render(request, 'core/register.html')
            
        user = User.objects.create_user(username=username, email=email, password=password)
        # Profile is created by signal, set the role and initial data
        profile = user.profile
        profile.role = role
        profile.save()
        
        login(request, user)
        messages.success(request, f"Welcome to AI-LMS, {username}!")
        return redirect('dashboard')
        
    return render(request, 'core/register.html')


def login_user(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
        
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')
        
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            messages.success(request, f"Welcome back, {username}!")
            return redirect('dashboard')
        else:
            messages.error(request, "Invalid username or password.")
            
    return render(request, 'core/login.html')


def logout_user(request):
    logout(request)
    messages.info(request, "You have been logged out.")
    return redirect('home')


@login_required
def settings_panel(request):
    profile = request.user.profile
    if request.method == 'POST':
        # Update profile settings
        profile.bio = request.POST.get('bio', '')
        profile.skills = request.POST.get('skills', '')
        profile.learning_interests = request.POST.get('learning_interests', '')
        profile.preferred_learning_style = request.POST.get('preferred_learning_style', 'socratic')
        
        # Save API key in session if provided
        api_key = request.POST.get('gemini_api_key', '')
        if api_key:
            request.session['GEMINI_API_KEY'] = api_key
            messages.success(request, "Gemini API Key saved for this session!")
        else:
            if 'GEMINI_API_KEY' in request.session:
                del request.session['GEMINI_API_KEY']
        
        profile.save()

        if request.POST.get('generate_ai_roadmap') == 'true':
            roadmap = generate_personalized_roadmap(
                profile.bio or '',
                profile.skills or '',
                profile.learning_interests or '',
                profile.preferred_learning_style,
                request=request
            )
            profile.ai_personalized_roadmap = roadmap
            profile.save()
            messages.success(request, "AI Personalization Career Roadmap generated successfully!")
            return redirect('settings_panel')
            
        messages.success(request, "Profile settings updated successfully.")
        return redirect('dashboard')
        
    session_key = request.session.get('GEMINI_API_KEY', '')
    return render(request, 'core/settings.html', {'profile': profile, 'session_key': session_key})

# ----------------- Dashboards -----------------

@login_required
def dashboard(request):
    profile = request.user.profile
    
    if profile.role == 'instructor':
        # Instructor Dashboard
        courses = Course.objects.filter(instructor=request.user).annotate(
            student_count=Count('enrolled_students')
        )
        total_students = Enrollment.objects.filter(course__instructor=request.user).count()
        submissions = AssignmentSubmission.objects.filter(
            assignment__course__instructor=request.user,
            instructor_grade__isnull=True
        ).order_by('-submitted_at')
        
        context = {
            'profile': profile,
            'courses': courses,
            'total_students': total_students,
            'pending_submissions': submissions,
        }
        return render(request, 'core/dashboard_instructor.html', context)
    else:
        # Student Dashboard
        enrollments = Enrollment.objects.filter(student=request.user)
        # Recommend courses based on student's learning interests
        interests = [i.strip().lower() for i in (profile.learning_interests or "").split(",") if i.strip()]
        all_courses = Course.objects.exclude(enrolled_students__student=request.user)
        
        recommended = []
        if interests:
            for course in all_courses:
                if any(tag in course.title.lower() or tag in course.category.lower() or tag in course.description.lower() for tag in interests):
                    recommended.append(course)
        
        # If no tags matched, just grab the latest
        if not recommended:
            recommended = list(all_courses[:3])
        else:
            recommended = recommended[:3]
            
        context = {
            'profile': profile,
            'enrollments': enrollments,
            'recommended_courses': recommended,
        }
        return render(request, 'core/dashboard_student.html', context)

# ----------------- Course Management -----------------

@login_required
def create_course(request):
    if request.user.profile.role != 'instructor':
        messages.error(request, "Only instructors can create courses.")
        return redirect('dashboard')
        
    if request.method == 'POST':
        title = request.POST.get('title')
        description = request.POST.get('description')
        category = request.POST.get('category')
        difficulty_level = request.POST.get('difficulty_level', 'beginner')
        duration = request.POST.get('duration', 10)
        price = request.POST.get('price', 0.00)
        
        course = Course.objects.create(
            title=title,
            description=description,
            category=category,
            difficulty_level=difficulty_level,
            duration=duration,
            price=price,
            instructor=request.user
        )
        
        # Optionally handle thumbnail upload
        if 'thumbnail' in request.FILES:
            course.thumbnail = request.FILES['thumbnail']
            course.save()
            
        messages.success(request, f"Course '{title}' created successfully! Now add some lessons.")
        return redirect('add_lesson', course_id=course.id)
        
    return render(request, 'core/create_course.html')


@login_required
def edit_course(request, course_id):
    course = get_object_or_400(Course, id=course_id)
    if course.instructor != request.user and course.instructor.username != 'ai_tutor':
        messages.error(request, "Only the course instructor can edit this course.")
        return redirect('course_detail', course_id=course.id)
        
    if request.method == 'POST':
        course.title = request.POST.get('title')
        course.description = request.POST.get('description')
        course.category = request.POST.get('category')
        course.difficulty_level = request.POST.get('difficulty_level', 'beginner')
        course.duration = request.POST.get('duration', 10)
        course.price = request.POST.get('price', 0.00)
        
        # Handle thumbnail upload/replacement
        if 'thumbnail' in request.FILES:
            course.thumbnail = request.FILES['thumbnail']
            
        course.save()
        messages.success(request, f"Course '{course.title}' updated successfully!")
        return redirect('course_detail', course_id=course.id)
        
    return render(request, 'core/edit_course.html', {'course': course})



@login_required
def create_course_ai(request):
    is_instructor = (request.user.profile.role == 'instructor')
    
    if request.method == 'POST':
        topic = request.POST.get('topic')
        if not topic:
            messages.error(request, "Please enter a topic for AI generation.")
            return redirect('create_course' if is_instructor else 'dashboard')
            
        try:
            # Determine if this came from our specific web forms
            has_custom_form = ('ai_custom_form' in request.POST)

            # Extract 20 customization parameters
            params = {
                'difficulty_level': request.POST.get('difficulty_level', 'beginner'),
                'num_lessons': int(request.POST.get('num_lessons', '3')),
                'tone': request.POST.get('tone', 'conversational'),
                'language': request.POST.get('language', 'English'),
                'include_exercises': 'yes' if (request.POST.get('include_exercises') == 'yes' or not has_custom_form) else 'no',
                'duration': int(request.POST.get('duration', '10')),
                'goal': request.POST.get('goal', 'building projects'),
                'prerequisites': request.POST.get('prerequisites', 'None'),
                'focus_skills': request.POST.get('focus_skills', 'Problem Solving'),
                'generate_quiz': request.POST.get('generate_quiz') == 'yes' or not has_custom_form,
                'generate_assignment': request.POST.get('generate_assignment') == 'yes' or not has_custom_form,
                'generate_flashcards': request.POST.get('generate_flashcards') == 'yes' or not has_custom_form,
                'tutor_vibe': request.POST.get('tutor_vibe', 'helpful peer'),
                'depth': request.POST.get('depth', 'deep-dive'),
                'industry': request.POST.get('industry', 'software engineering'),
                'gamified': request.POST.get('gamified') == 'yes' or not has_custom_form,
                'discussion_prompts': request.POST.get('discussion_prompts') == 'yes' or not has_custom_form,
                'code_snippets': request.POST.get('code_snippets') == 'yes' or not has_custom_form,
                'case_studies': request.POST.get('case_studies') == 'yes' or not has_custom_form,
                'layout_style': request.POST.get('layout_style', 'prose'),
            }

            # Generate course details and lessons
            ai_data = generate_ai_course(topic, request=request, **params)
            
            # Establish instructor target
            if is_instructor:
                instructor_user = request.user
            else:
                instructor_user, _ = User.objects.get_or_create(
                    username='ai_tutor',
                    defaults={'email': 'ai_tutor@lms.com', 'first_name': 'AI', 'last_name': 'Tutor'}
                )
                # Ensure the AI Tutor profile role is set to instructor
                if not hasattr(instructor_user, 'profile'):
                    UserProfile.objects.create(user=instructor_user, role='instructor')
                elif instructor_user.profile.role != 'instructor':
                    instructor_user.profile.role = 'instructor'
                    instructor_user.profile.save()
            
            # Create the course
            course = Course.objects.create(
                title=ai_data.get('title', f"Introduction to {topic}"),
                description=ai_data.get('description', ''),
                category=ai_data.get('category', 'General'),
                difficulty_level=params['difficulty_level'],
                duration=params['duration'],
                price=0.00,
                instructor=instructor_user
            )

            # Optionally handle thumbnail upload
            if 'thumbnail' in request.FILES:
                course.thumbnail = request.FILES['thumbnail']
                course.save()
            
            # Create the lessons
            lessons_list = ai_data.get('lessons', [])
            full_content_text = ""
            for index, lesson_data in enumerate(lessons_list):
                lesson_title = lesson_data.get('title', f"Chapter {index+1}")
                lesson_content = lesson_data.get('content', '')
                lesson = Lesson.objects.create(
                    course=course,
                    title=lesson_title,
                    content=lesson_content,
                    order=lesson_data.get('order', index+1)
                )
                full_content_text += f"\n\nLesson: {lesson_title}\n{lesson_content}"
                
                # Auto-generate flashcards for this lesson if requested
                if params['generate_flashcards']:
                    try:
                        fc_data = generate_flashcards_and_summaries(course.title, lesson_content, request)
                        for fc in fc_data.get('flashcards', []):
                            Flashcard.objects.create(
                                course=course,
                                front=fc['front'],
                                back=fc['back']
                            )
                    except Exception as e:
                        import logging
                        logging.getLogger(__name__).error(f"Failed to auto-generate flashcards: {e}")
            
            # Auto-generate a quiz for this course if requested
            if params['generate_quiz']:
                try:
                    quiz_questions = generate_ai_quiz(course.title, full_content_text, 5, request)
                    quiz = Quiz.objects.create(course=course, title=f"AI Quiz: {course.title}", generated_by_ai=True)
                    for q in quiz_questions:
                        Question.objects.create(
                            quiz=quiz,
                            question_text=q['question_text'],
                            option_a=q['option_a'],
                            option_b=q['option_b'],
                            option_c=q['option_c'],
                            option_d=q['option_d'],
                            correct_option=q['correct_option'],
                            explanation=q.get('explanation', '')
                        )
                except Exception as e:
                    import logging
                    logging.getLogger(__name__).error(f"Failed to auto-generate quiz: {e}")
 
            # Auto-generate an assignment if requested
            if params['generate_assignment']:
                try:
                    Assignment.objects.create(
                        course=course,
                        title=f"Final Assignment: {course.title}",
                        description=f"Based on the course syllabus of '{course.title}' (Difficulty: {params['difficulty_level']}), write a comprehensive summary explaining the key concepts. Focus on {params['focus_skills']}. Your submission must be at least 300 words.",
                        max_score=100,
                        deadline=timezone.now() + timezone.timedelta(days=7)
                    )
                except Exception as e:
                    import logging
                    logging.getLogger(__name__).error(f"Failed to auto-generate assignment: {e}")
                
            if is_instructor:
                messages.success(request, f"AI has successfully generated course '{course.title}' with {len(lessons_list)} lessons!")
                return redirect('add_lesson', course_id=course.id)
            else:
                # Automatically enroll the student
                Enrollment.objects.create(student=request.user, course=course)
                messages.success(request, f"AI has successfully built your custom course '{course.title}'! Start studying below.")
                return redirect('learn_course_index', course_id=course.id)
                
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Error generating course via AI: {e}")
            messages.error(request, f"An error occurred while generating the course: {e}")
            return redirect('create_course' if is_instructor else 'dashboard')
            
    return redirect('create_course' if is_instructor else 'dashboard')


@login_required
def add_lesson(request, course_id):
    course = get_object_or_400(Course, id=course_id, instructor=request.user)
    
    if request.method == 'POST':
        title = request.POST.get('title')
        content = request.POST.get('content')
        video_url = request.POST.get('video_url', '')
        order = request.POST.get('order', 1)
        
        lesson = Lesson.objects.create(
            course=course,
            title=title,
            content=content,
            video_url=video_url,
            order=order
        )
        
        if 'doc_file' in request.FILES:
            lesson.doc_file = request.FILES['doc_file']
            lesson.save()
            
        # Trigger background processing to auto-generate summary and flashcards using AI
        # Since we want it instantly for a snappy demo, we will do it inline or create placeholder flashcards
        try:
            ai_data = generate_flashcards_and_summaries(course.title, content, request)
            for fc in ai_data.get('flashcards', []):
                Flashcard.objects.create(
                    course=course,
                    front=fc['front'],
                    back=fc['back']
                )
        except Exception as e:
            logger.error(f"Failed to auto-generate flashcards: {e}")
            
        messages.success(request, f"Lesson '{title}' added successfully!")
        
        if 'add_another' in request.POST:
            return redirect('add_lesson', course_id=course.id)
        return redirect('course_detail', course_id=course.id)
        
    lessons = course.lessons.all()
    return render(request, 'core/add_lesson.html', {'course': course, 'lessons': lessons})


def course_detail(request, course_id):
    course = get_object_or_400(Course, id=course_id)
    lessons = course.lessons.all()
    is_enrolled = False
    progress = 0
    
    if request.user.is_authenticated:
        enrollment = Enrollment.objects.filter(student=request.user, course=course).first()
        if enrollment:
            is_enrolled = True
            progress = enrollment.progress_percentage
            
    context = {
        'course': course,
        'lessons': lessons,
        'is_enrolled': is_enrolled,
        'progress': progress,
    }
    return render(request, 'core/course_detail.html', context)


@login_required
def enroll_course(request, course_id):
    course = get_object_or_400(Course, id=course_id)
    if request.user.profile.role == 'instructor':
        messages.error(request, "Instructors cannot enroll in courses.")
        return redirect('course_detail', course_id=course.id)
        
    enrollment, created = Enrollment.objects.get_or_create(student=request.user, course=course)
    if created:
        messages.success(request, f"Enrolled in {course.title} successfully! Happy learning!")
        # Create initial progress tracker if lessons exist
        lessons = course.lessons.all()
        if lessons.exists():
            # Redirect to first lesson
            return redirect('learn_course', course_id=course.id, lesson_id=lessons.first().id)
            
    return redirect('learn_course_index', course_id=course.id)

# ----------------- Learning Interface & AI Chat -----------------

@login_required
def learn_course_index(request, course_id):
    course = get_object_or_400(Course, id=course_id)
    is_instructor = (course.instructor == request.user)
    if not is_instructor:
        enrollment = get_object_or_400(Enrollment, student=request.user, course=course)
    lessons = course.lessons.all()
    
    if not lessons.exists():
        messages.info(request, "This course doesn't have any lessons yet.")
        return redirect('course_detail', course_id=course.id)
        
    return redirect('learn_course', course_id=course.id, lesson_id=lessons.first().id)


@login_required
def learn_course(request, course_id, lesson_id):
    course = get_object_or_400(Course, id=course_id)
    is_instructor = (course.instructor == request.user)
    enrollment = None
    if not is_instructor:
        enrollment = get_object_or_400(Enrollment, student=request.user, course=course)
        
    lesson = get_object_or_400(Lesson, id=lesson_id, course=course)
    lessons = course.lessons.all()
    
    # Progress check
    completed_lessons = []
    if not is_instructor:
        completed_lessons = LessonProgress.objects.filter(
            student=request.user, lesson__course=course, completed=True
        ).values_list('lesson_id', flat=True)
    
    # Quizzes, Assignments, Flashcards, Discussions
    quizzes = course.quizzes.all()
    assignments = course.assignments.all()
    flashcards = course.flashcards.all()
    posts = course.posts.all().order_by('-created_at')
    
    # AI chat messages history for this course
    chat_messages = AIChatMessage.objects.filter(user=request.user, course=course).order_by('created_at')
    
    # Lesson-specific comments
    lesson_comments = lesson.comments.all().order_by('created_at')
    
    context = {
        'course': course,
        'lesson': lesson,
        'lessons': lessons,
        'completed_lessons': completed_lessons,
        'quizzes': quizzes,
        'assignments': assignments,
        'flashcards': flashcards,
        'posts': posts,
        'chat_messages': chat_messages,
        'progress': enrollment.progress_percentage if enrollment else 100,
        'lesson_comments': lesson_comments,
    }
    return render(request, 'core/learn.html', context)


@login_required
def toggle_lesson_complete(request, course_id, lesson_id):
    course = get_object_or_400(Course, id=course_id)
    enrollment = get_object_or_400(Enrollment, student=request.user, course=course)
    lesson = get_object_or_400(Lesson, id=lesson_id, course=course)
    
    progress_obj, created = LessonProgress.objects.get_or_create(student=request.user, lesson=lesson)
    
    # Toggle completeness
    was_completed = progress_obj.completed
    progress_obj.completed = not was_completed
    progress_obj.save()
    
    # Recalculate course progress
    total_lessons = course.lessons.count()
    completed_count = LessonProgress.objects.filter(
        student=request.user, lesson__course=course, completed=True
    ).count()
    
    if total_lessons > 0:
        enrollment.progress_percentage = int((completed_count / total_lessons) * 100)
    else:
        enrollment.progress_percentage = 0
    enrollment.save()
    
    # Award gamification XP points
    profile = request.user.profile
    if not was_completed:
        # Student completed lesson
        profile.xp_points += 10
        profile.streak += 1
        messages.success(request, f"Lesson completed! +10 XP awarded. Streak: {profile.streak} days!")
    else:
        # Student marked incomplete
        profile.xp_points = max(0, profile.xp_points - 10)
        messages.info(request, "Lesson marked as incomplete.")
        
    profile.save()
    
    # Check if 100% complete, if so award a certificate boost
    if enrollment.progress_percentage == 100:
        profile.certificates_count = Enrollment.objects.filter(student=request.user, progress_percentage=100).count()
        profile.xp_points += 100
        profile.save()
        messages.success(request, "Congratulations! You have completed the course! +100 XP awarded. Your certificate is ready!")
        
    return redirect('learn_course', course_id=course.id, lesson_id=lesson.id)


@login_required
def ai_chat_ajax(request, course_id):
    if request.method == 'POST':
        course = get_object_or_400(Course, id=course_id)
        user_message = request.POST.get('message')
        lesson_id = request.POST.get('lesson_id')
        lesson = get_object_or_400(Lesson, id=lesson_id, course=course) if lesson_id else None
        
        # Load recent chat history
        history_objs = AIChatMessage.objects.filter(user=request.user, course=course).order_by('-created_at')[:5]
        chat_history = []
        for h in reversed(history_objs):
            chat_history.append({'role': 'user', 'text': h.message})
            chat_history.append({'role': 'model', 'text': h.response})
            
        lesson_content = lesson.content if lesson else course.description
        lesson_title = lesson.title if lesson else "General Course Q&A"
        
        # Call Gemini
        ai_response = get_ai_tutor_response(
            course_title=course.title,
            lesson_title=lesson_title,
            lesson_content=lesson_content,
            chat_history=chat_history,
            user_message=user_message,
            request=request
        )
        
        # Save to DB
        AIChatMessage.objects.create(
            user=request.user,
            course=course,
            message=user_message,
            response=ai_response
        )
        
        # Reward 1 XP for engaging with AI tutor
        profile = request.user.profile
        profile.xp_points += 1
        profile.save()
        
        return JsonResponse({
            'status': 'success',
            'response': ai_response
        })
        
    return JsonResponse({'status': 'error', 'message': 'Invalid HTTP method.'}, status=400)

# ----------------- AI Quizzes -----------------

@login_required
def create_ai_quiz(request, course_id):
    course = get_object_or_400(Course, id=course_id)
    is_instructor = (course.instructor == request.user)
    is_enrolled_student = Enrollment.objects.filter(student=request.user, course=course).exists()
    is_ai_tutor_course = (course.instructor.username == 'ai_tutor')
    
    if not (is_instructor or (is_enrolled_student and is_ai_tutor_course)):
        messages.error(request, "You do not have permission to generate a quiz for this course.")
        return redirect('dashboard')
        
    lessons = course.lessons.all()
    
    if not lessons.exists():
        messages.error(request, "Create at least one lesson before generating a quiz.")
        return redirect('learn_course_index', course_id=course.id)
        
    if request.method == 'POST':
        title = request.POST.get('title', f"AI Quiz: {course.title}")
        num_questions = int(request.POST.get('num_questions', 5))
        difficulty = request.POST.get('difficulty', 'intermediate')
        quiz_format = request.POST.get('quiz_format', 'mcq')
        lesson_focus = request.POST.get('lesson_focus', 'all')
        
        # Determine the content focus for the quiz
        if lesson_focus == 'all':
            full_content = "\n\n".join([f"Lesson: {l.title}\n{l.content}" for l in lessons])
        else:
            try:
                focused_lesson = lessons.get(id=int(lesson_focus))
                full_content = f"Lesson: {focused_lesson.title}\n{focused_lesson.content}"
            except (ValueError, Lesson.DoesNotExist):
                full_content = "\n\n".join([f"Lesson: {l.title}\n{l.content}" for l in lessons])
        
        try:
            quiz_questions = generate_ai_quiz(
                course_title=course.title,
                content_text=full_content,
                num_questions=num_questions,
                request=request,
                difficulty=difficulty,
                quiz_format=quiz_format
            )
            
            # Create Quiz
            quiz = Quiz.objects.create(course=course, title=title, generated_by_ai=True)
            for q in quiz_questions:
                Question.objects.create(
                    quiz=quiz,
                    question_text=q['question_text'],
                    option_a=q['option_a'],
                    option_b=q['option_b'],
                    option_c=q['option_c'],
                    option_d=q['option_d'],
                    correct_option=q['correct_option'],
                    explanation=q.get('explanation', '')
                )
            messages.success(request, f"AI Quiz '{title}' with {len(quiz_questions)} questions generated successfully!")
            return redirect('learn_course_index', course_id=course.id)
        except Exception as e:
            messages.error(request, f"Failed to generate quiz: {e}")
            return redirect('dashboard')
            
    return render(request, 'core/create_quiz.html', {'course': course, 'lessons': lessons})


@login_required
def take_quiz(request, course_id, quiz_id):
    course = get_object_or_400(Course, id=course_id)
    quiz = get_object_or_400(Quiz, id=quiz_id, course=course)
    questions = quiz.questions.all()
    
    if request.method == 'POST':
        score = 0
        total_questions = questions.count()
        answers_report = []
        
        for q in questions:
            user_ans = request.POST.get(f"q_{q.id}")
            is_correct = (user_ans == q.correct_option)
            if is_correct:
                score += 1
            answers_report.append({
                'question': q,
                'user_answer': user_ans,
                'correct_answer': q.correct_option,
                'is_correct': is_correct,
                'explanation': q.explanation
            })
            
        # Save Quiz Attempt
        QuizAttempt.objects.create(
            student=request.user,
            quiz=quiz,
            score=score,
            total_questions=total_questions
        )
        
        # Award gamification XP
        profile = request.user.profile
        percentage = int((score / total_questions) * 100) if total_questions > 0 else 0
        xp_earned = percentage // 2 # e.g. 80% score gives 40 XP
        
        # Double XP if perfect score
        if percentage == 100:
            xp_earned += 20
            
        profile.xp_points += xp_earned
        profile.save()
        
        context = {
            'course': course,
            'quiz': quiz,
            'score': score,
            'total_questions': total_questions,
            'percentage': percentage,
            'xp_earned': xp_earned,
            'report': answers_report,
        }
        return render(request, 'core/quiz_result.html', context)
        
    return render(request, 'core/take_quiz.html', {'course': course, 'quiz': quiz, 'questions': questions})

# ----------------- AI Assignments -----------------

@login_required
def create_assignment(request, course_id):
    course = get_object_or_400(Course, id=course_id)
    is_instructor = (course.instructor == request.user)
    is_enrolled_student = Enrollment.objects.exists() and Enrollment.objects.filter(student=request.user, course=course).exists()
    is_ai_tutor_course = (course.instructor.username == 'ai_tutor')
    
    if not (is_instructor or (is_enrolled_student and is_ai_tutor_course)):
        messages.error(request, "You do not have permission to add assignments to this course.")
        return redirect('dashboard')
        
    lessons = course.lessons.all()
    
    if request.method == 'POST':
        generation_mode = request.POST.get('generation_mode', 'manual')
        max_score = int(request.POST.get('max_score', 100))
        deadline_str = request.POST.get('deadline')
        
        # Convert deadline to timezone aware datetime
        deadline = timezone.datetime.fromisoformat(deadline_str)
        
        if generation_mode == 'ai':
            difficulty = request.POST.get('difficulty', 'intermediate')
            focus = request.POST.get('focus', 'coding project')
            lesson_focus = request.POST.get('lesson_focus', 'all')
            
            if not lessons.exists():
                messages.error(request, "Create at least one lesson before generating an assignment.")
                return redirect('learn_course_index', course_id=course.id)
                
            if lesson_focus == 'all':
                full_content = "\n\n".join([f"Lesson: {l.title}\n{l.content}" for l in lessons])
            else:
                try:
                    focused_lesson = lessons.get(id=int(lesson_focus))
                    full_content = f"Lesson: {focused_lesson.title}\n{focused_lesson.content}"
                except (ValueError, Lesson.DoesNotExist):
                    full_content = "\n\n".join([f"Lesson: {l.title}\n{l.content}" for l in lessons])
            
            try:
                ai_data = generate_ai_assignment(
                    course_title=course.title,
                    content_text=full_content,
                    request=request,
                    difficulty=difficulty,
                    focus=focus
                )
                title = ai_data.get('title', f"AI Assignment: {course.title}")
                description = ai_data.get('description', '')
            except Exception as e:
                messages.error(request, f"AI generation failed: {e}")
                return redirect('learn_course_index', course_id=course.id)
        else:
            title = request.POST.get('title')
            description = request.POST.get('description')
            
        Assignment.objects.create(
            course=course,
            title=title,
            description=description,
            max_score=max_score,
            deadline=deadline
        )
        messages.success(request, f"Assignment '{title}' created successfully!")
        return redirect('learn_course_index', course_id=course.id)
        
    return render(request, 'core/create_assignment.html', {'course': course, 'lessons': lessons})


@login_required
def submit_assignment(request, course_id, assignment_id):
    course = get_object_or_400(Course, id=course_id)
    assignment = get_object_or_400(Assignment, id=assignment_id, course=course)
    
    if request.method == 'POST':
        submission_text = request.POST.get('submission_text', '')
        
        # Handle file upload if present
        sub_file = request.FILES.get('submission_file')
        
        # Evaluate with AI (Gemini)
        eval_result = evaluate_assignment_submission(
            assignment_title=assignment.title,
            rubric=assignment.description,
            submission_text=submission_text,
            request=request
        )
        
        submission = AssignmentSubmission.objects.create(
            assignment=assignment,
            student=request.user,
            submission_text=submission_text,
            submission_file=sub_file,
            ai_score=eval_result.get('score', 0),
            ai_feedback=eval_result.get('feedback', '')
        )
        
        # Award gamification XP
        profile = request.user.profile
        profile.xp_points += 50
        profile.save()
        
        messages.success(request, "Assignment submitted successfully! AI grading complete. +50 XP awarded!")
        return redirect('learn_course', course_id=course.id, lesson_id=course.lessons.first().id)
        
    # Check if student already submitted
    existing_submission = AssignmentSubmission.objects.filter(assignment=assignment, student=request.user).first()
    return render(request, 'core/submit_assignment.html', {
        'course': course,
        'assignment': assignment,
        'existing_submission': existing_submission
    })


@login_required
def grade_submission(request, submission_id):
    submission = get_object_or_400(AssignmentSubmission, id=submission_id, assignment__course__instructor=request.user)
    
    if request.method == 'POST':
        grade = int(request.POST.get('grade'))
        submission.instructor_grade = grade
        submission.save()
        
        # Inform student / notify
        messages.success(request, f"Submission graded successfully! Score: {grade}")
        return redirect('dashboard')
        
    return render(request, 'core/grade_submission.html', {'submission': submission})

# ----------------- Discussion Forum -----------------

@login_required
def add_post(request, course_id):
    course = get_object_or_400(Course, id=course_id)
    if request.method == 'POST':
        title = request.POST.get('title')
        content = request.POST.get('content')
        
        DiscussionPost.objects.create(
            course=course,
            author=request.user,
            title=title,
            content=content
        )
        
        # Award 5 XP for active forum participation
        profile = request.user.profile
        profile.xp_points += 5
        profile.save()
        
        messages.success(request, "Forum post published! +5 XP awarded.")
        return redirect('learn_course', course_id=course.id, lesson_id=course.lessons.first().id)
    return redirect('learn_course_index', course_id=course.id)


@login_required
def view_post(request, course_id, post_id):
    course = get_object_or_400(Course, id=course_id)
    post = get_object_or_400(DiscussionPost, id=post_id, course=course)
    comments = post.comments.all().order_by('created_at')
    
    if request.method == 'POST':
        content = request.POST.get('content')
        Comment.objects.create(
            post=post,
            author=request.user,
            content=content
        )
        # Award 2 XP for replies
        profile = request.user.profile
        profile.xp_points += 2
        profile.save()
        
        messages.success(request, "Reply posted!")
        return redirect('view_post', course_id=course.id, post_id=post.id)
        
    return render(request, 'core/forum_post.html', {
        'course': course,
        'post': post,
        'comments': comments
    })

# ----------------- Gamification & Leaderboard -----------------

def leaderboard(request):
    from django.db.models import Sum, Max
    
    sort_by = request.GET.get('sort', 'xp')
    if sort_by == 'streak':
        profiles = UserProfile.objects.all().order_by('-streak', '-xp_points')[:20]
    elif sort_by == 'certs':
        profiles = UserProfile.objects.all().order_by('-certificates_count', '-xp_points')[:20]
    else:
        profiles = UserProfile.objects.all().order_by('-xp_points')[:20]
    
    # Inject badges dynamically based on XP/Accomplishments
    leaderboard_data = []
    for rank, prof in enumerate(profiles, 1):
        badges = []
        if prof.xp_points >= 500:
            badges.append({"name": "AI Grandmaster", "color": "from-purple-600 to-indigo-600", "icon": "👑"})
        elif prof.xp_points >= 200:
            badges.append({"name": "Knowledge Seeker", "color": "from-blue-500 to-cyan-500", "icon": "⚡"})
        else:
            badges.append({"name": "Novice Learner", "color": "from-gray-400 to-gray-500", "icon": "🌱"})
            
        if prof.streak >= 5:
            badges.append({"name": "Streak King", "color": "from-orange-500 to-red-500", "icon": "🔥"})
        if prof.certificates_count >= 1:
            badges.append({"name": "Certified", "color": "from-emerald-500 to-teal-500", "icon": "🎓"})
            
        leaderboard_data.append({
            'rank': rank,
            'profile': prof,
            'badges': badges
        })
        
    # Summary Metrics
    total_xp = UserProfile.objects.aggregate(total_xp=Sum('xp_points'))['total_xp'] or 0
    total_certs = UserProfile.objects.aggregate(total_certs=Sum('certificates_count'))['total_certs'] or 0
    max_streak = UserProfile.objects.aggregate(max_streak=Max('streak'))['max_streak'] or 0
    total_learners = UserProfile.objects.count()
    
    # User Rank and Next Rank details
    user_rank = None
    next_user = None
    xp_needed_for_next = 0
    
    if request.user.is_authenticated:
        try:
            my_profile = request.user.profile
            # Calculate rank
            user_rank = UserProfile.objects.filter(xp_points__gt=my_profile.xp_points).count() + 1
            # Find the user just above us in XP
            next_user_profile = UserProfile.objects.filter(xp_points__gt=my_profile.xp_points).order_by('xp_points').first()
            if next_user_profile:
                next_user = next_user_profile.user.username
                xp_needed_for_next = next_user_profile.xp_points - my_profile.xp_points
        except Exception:
            pass

    # Analytics for Charts
    # 1. Top 5 scholars chart data
    top_5_profiles = UserProfile.objects.all().order_by('-xp_points')[:5]
    top_5_names = [p.user.username for p in top_5_profiles]
    top_5_xps = [p.xp_points for p in top_5_profiles]
    
    # 2. Level distribution counts
    novices = UserProfile.objects.filter(xp_points__lt=200).count()
    seekers = UserProfile.objects.filter(xp_points__gte=200, xp_points__lt=500).count()
    grandmasters = UserProfile.objects.filter(xp_points__gte=500).count()
    
    context = {
        'leaderboard': leaderboard_data,
        'sort_by': sort_by,
        'total_xp': total_xp,
        'total_certs': total_certs,
        'max_streak': max_streak,
        'total_learners': total_learners,
        'user_rank': user_rank,
        'next_user': next_user,
        'xp_needed_for_next': xp_needed_for_next,
        'top_5_names_json': json.dumps(top_5_names),
        'top_5_xps_json': json.dumps(top_5_xps),
        'level_dist': json.dumps([novices, seekers, grandmasters])
    }
    
    return render(request, 'core/leaderboard.html', context)

# ----------------- Certificates & Verifications -----------------

@login_required
def view_certificate(request, enrollment_id):
    enrollment = get_object_or_400(Enrollment, id=enrollment_id, student=request.user)
    if enrollment.progress_percentage < 100:
        messages.error(request, "You must complete 100% of the course content before generating your certificate.")
        return redirect('learn_course_index', course_id=enrollment.course.id)
        
    # Generate verification details
    current_date = timezone.now().strftime("%B %d, %Y")
    
    context = {
        'enrollment': enrollment,
        'student_name': f"{request.user.first_name} {request.user.last_name}" if request.user.first_name else request.user.username,
        'issue_date': current_date,
        'verify_url': request.build_absolute_uri(f"/verify-certificate/{enrollment.id}/")
    }
    return render(request, 'core/certificate.html', context)


def verify_certificate(request, enrollment_id):
    enrollment = get_object_or_400(Enrollment, id=enrollment_id)
    if enrollment.progress_percentage < 100:
        return render(request, 'core/verify.html', {'status': 'invalid', 'enrollment': enrollment})
        
    student_name = f"{enrollment.student.first_name} {enrollment.student.last_name}" if enrollment.student.first_name else enrollment.student.username
    return render(request, 'core/verify.html', {
        'status': 'valid',
        'enrollment': enrollment,
        'student_name': student_name,
        'verify_date': enrollment.enrolled_at.strftime("%B %d, %Y")
    })

def privacy_policy(request):
    return render(request, 'core/privacy_policy.html')

def terms_of_service(request):
    return render(request, 'core/terms_of_service.html')

def support(request):
    if request.method == 'POST':
        from django.contrib import messages
        messages.success(request, "Your support request has been submitted successfully. Our AI agent is already reviewing the details!")
        return redirect('support')
    return render(request, 'core/support.html')


# ----------------- 5 Major Features views -----------------

@login_required
def study_space(request):
    return render(request, 'core/study_space.html')


@login_required
@csrf_exempt
def study_space_ai_chat(request):
    """
    Dedicated AI chat endpoint for the Virtual Study Space.
    Accepts JSON body: {"message": "..."} 
    Returns JSON: {"response": "..."}
    """
    if request.method != 'POST':
        return JsonResponse({'error': 'Only POST method is allowed.'}, status=400)

    try:
        data = json.loads(request.body)
        user_message = data.get('message', '').strip()
    except (json.JSONDecodeError, ValueError):
        user_message = request.POST.get('message', '').strip()

    if not user_message:
        return JsonResponse({'error': 'Message is required.'}, status=400)

    # Build a simple history from the user's recent study-space AI chat messages
    # We reuse AIChatMessage with course=None placeholder (use a system course)
    from .ai_utils import get_ai_tutor_response, configure_gemini, generate_content_with_fallback

    # Call Gemini with a free-form study companion prompt
    ai_response = None
    if configure_gemini(request):
        try:
            # Determine user learning style
            style_instruction = ""
            if hasattr(request.user, 'profile'):
                style = request.user.profile.preferred_learning_style
                if style == 'socratic':
                    style_instruction = "Use a Socratic style: guide the student by asking progressive leading questions."
                elif style == 'code-heavy':
                    style_instruction = "Use a practical code-heavy style: include illustrative code snippets whenever relevant."
                elif style == 'summarized':
                    style_instruction = "Use a summarized style: keep answers concise with key points in bold bullet lists."
                elif style == 'eli5':
                    style_instruction = "Use ELI5 style: explain with simple analogies a 5-year-old could understand."

            prompt = (
                f"You are StudyBuddy, a friendly and knowledgeable AI study companion. "
                f"Help the student with any question — whether it's explaining a concept, "
                f"quizzing them, writing code, brainstorming, or offering study tips. "
                f"Always respond in a clear, structured, educational format using markdown. "
                f"{style_instruction} "
                f"Student's question or request: {user_message}"
            )
            response = generate_content_with_fallback(prompt)
            ai_response = response.text
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"StudySpace AI Chat error: {e}")

    if not ai_response:
        # Offline fallback
        ai_response = (
            f"**[StudyBuddy — Offline Mode]**\n\n"
            f"You asked: *\"{user_message}\"*\n\n"
            f"I'm currently running without a live AI connection. "
            f"Please verify your **Gemini API Key** in the Settings panel to get real-time AI responses. "
            f"In the meantime, try breaking your question into smaller parts and researching each piece individually!"
        )

    # Award 1 XP for engaging with the study AI
    try:
        profile = request.user.profile
        profile.xp_points += 1
        profile.save()
    except Exception:
        pass

    return JsonResponse({'response': ai_response})




@login_required
def flashcards_arena(request):
    # Get all flashcards generated for courses where the user is enrolled or created
    enrolled_courses = Enrollment.objects.filter(student=request.user).values_list('course_id', flat=True)
    created_courses = Course.objects.filter(instructor=request.user).values_list('id', flat=True)
    all_allowed_courses = list(enrolled_courses) + list(created_courses)
    
    flashcards = Flashcard.objects.filter(course_id__in=all_allowed_courses).order_by('-created_at')
    
    # Also fetch all distinct flashcard courses/decks
    courses_with_flashcards = Course.objects.filter(id__in=all_allowed_courses, flashcards__isnull=False).distinct()
    
    return render(request, 'core/flashcards_arena.html', {
        'flashcards': flashcards,
        'courses': courses_with_flashcards
    })


@login_required
@csrf_exempt
def generate_flashcards_ai_ajax(request):
    if request.method == 'POST':
        topic = request.POST.get('topic', '').strip()
        count = int(request.POST.get('count', '5'))
        
        if not topic:
            return JsonResponse({'success': False, 'error': 'Topic is required.'})
            
        # Create a course container representing the custom flashcard deck
        course, _ = Course.objects.get_or_create(
            title=f"AI Deck: {topic}",
            defaults={
                'description': f"Custom AI-generated flashcard deck to study: {topic}",
                'category': 'Flashcards',
                'difficulty_level': 'intermediate',
                'instructor': request.user,
                'duration': 1
            }
        )
        
        # Auto enroll the user in this deck's course container
        Enrollment.objects.get_or_create(student=request.user, course=course)
        
        # Call LLM helper
        fc_data = generate_custom_flashcards(topic, count, request)
        
        created_flashcards = []
        for item in fc_data.get('flashcards', []):
            fc = Flashcard.objects.create(
                course=course,
                front=item.get('front', 'Question'),
                back=item.get('back', 'Answer')
            )
            created_flashcards.append({
                'id': fc.id,
                'front': fc.front,
                'back': fc.back
            })
            
        # Award 15 XP points for generating flashcards
        profile = request.user.profile
        profile.xp_points += 15
        profile.save()
        
        return JsonResponse({
            'success': True,
            'flashcards': created_flashcards,
            'course_title': course.title,
            'xp_awarded': 15
        })
        
    return JsonResponse({'success': False, 'error': 'Invalid request method.'})


@login_required
def get_deck_flashcards_ajax(request, course_id):
    """Return all flashcards for a given course deck as JSON."""
    # Verify the user has access to this course
    enrolled = Enrollment.objects.filter(student=request.user, course_id=course_id).exists()
    is_instructor = Course.objects.filter(id=course_id, instructor=request.user).exists()

    if not enrolled and not is_instructor:
        return JsonResponse({'success': False, 'error': 'Access denied.'}, status=403)

    course = get_object_or_400(Course, id=course_id)
    flashcard_qs = Flashcard.objects.filter(course_id=course_id).order_by('id')

    card_list = [{'id': fc.id, 'front': fc.front, 'back': fc.back} for fc in flashcard_qs]

    return JsonResponse({
        'success': True,
        'course_title': course.title,
        'flashcards': card_list,
    })


@login_required
def roadmaps(request):
    user_roadmaps = request.user.roadmaps.all().prefetch_related('milestones').order_by('-created_at')
    # Serialize roadmaps for easy JavaScript access
    serialized_roadmaps = []
    for rm in user_roadmaps:
        milestones_list = []
        for m in rm.milestones.all():
            milestones_list.append({
                'id': m.id,
                'title': m.title,
                'description': m.description,
                'duration': m.duration,
                'skills': m.skills,
                'resources': json.loads(m.resources) if m.resources else [],
                'is_completed': m.is_completed
            })
        serialized_roadmaps.append({
            'id': rm.id,
            'goal': rm.goal,
            'title': rm.title,
            'description': rm.description,
            'milestones': milestones_list
        })
        
    return render(request, 'core/roadmaps.html', {
        'roadmaps': serialized_roadmaps,
        'roadmaps_json': json.dumps(serialized_roadmaps)
    })


@login_required
@csrf_exempt
def generate_roadmap_ai_ajax(request):
    if request.method == 'POST':
        goal = request.POST.get('goal', '').strip()
        if not goal:
            return JsonResponse({'success': False, 'error': 'Goal is required.'})
            
        # Generate learning roadmap using LLM helper
        roadmap_data = generate_learning_roadmap(goal, request)
        
        # Create user roadmap
        roadmap_obj = UserRoadmap.objects.create(
            user=request.user,
            goal=goal,
            title=roadmap_data.get('title', f"Roadmap for {goal}"),
            description=roadmap_data.get('description', '')
        )
        
        # Create milestones
        milestones = roadmap_data.get('milestones', [])
        for idx, ms in enumerate(milestones):
            resources_list = ms.get('resources', [])
            resources_json = json.dumps(resources_list)
            
            UserRoadmapMilestone.objects.create(
                roadmap=roadmap_obj,
                title=ms.get('title', f"Phase {idx+1}"),
                description=ms.get('description', ''),
                duration=ms.get('duration', ''),
                skills=ms.get('skills', ''),
                resources=resources_json,
                order=idx + 1
            )
            
        # Build serialized response
        milestones_data = []
        for m in roadmap_obj.milestones.all():
            milestones_data.append({
                'id': m.id,
                'title': m.title,
                'description': m.description,
                'duration': m.duration,
                'skills': m.skills,
                'resources': json.loads(m.resources) if m.resources else [],
                'is_completed': m.is_completed
            })
            
        # Award 10 XP points for constructing a roadmap
        profile = request.user.profile
        profile.xp_points += 10
        profile.save()
        
        return JsonResponse({
            'success': True,
            'roadmap': {
                'id': roadmap_obj.id,
                'goal': roadmap_obj.goal,
                'title': roadmap_obj.title,
                'description': roadmap_obj.description,
                'milestones': milestones_data
            },
            'xp_awarded': 10
        })
        
    return JsonResponse({'success': False, 'error': 'Invalid request method.'})


@login_required
@csrf_exempt
def toggle_milestone_ajax(request, milestone_id):
    if request.method == 'POST':
        milestone = get_object_or_400(UserRoadmapMilestone, id=milestone_id, roadmap__user=request.user)
        
        # Toggle state
        milestone.is_completed = not milestone.is_completed
        if milestone.is_completed:
            milestone.completed_at = timezone.now()
            # Award +25 XP
            profile = request.user.profile
            profile.xp_points += 25
            profile.save()
            xp_awarded = 25
        else:
            milestone.completed_at = None
            # Deduct XP if toggled off
            profile = request.user.profile
            profile.xp_points = max(0, profile.xp_points - 25)
            profile.save()
            xp_awarded = -25
            
        milestone.save()
        
        return JsonResponse({
            'success': True,
            'is_completed': milestone.is_completed,
            'xp_awarded': xp_awarded,
            'total_xp': request.user.profile.xp_points
        })
        
    return JsonResponse({'success': False, 'error': 'Invalid request method.'})


@login_required
def quests(request):
    profile = request.user.profile
    xp = profile.xp_points
    
    # Gamification calculations
    level = (xp // 100) + 1
    xp_in_level = xp % 100
    xp_to_next = 100 - xp_in_level
    
    # Fetch quest completions today
    today = timezone.now().date()
    completed_today = list(DailyQuestCompletion.objects.filter(
        user=request.user,
        completed_date=today
    ).values_list('quest_key', flat=True))
    
    # Dyn badges
    badges = []
    if xp >= 500:
        badges.append({"name": "AI Grandmaster", "color": "from-purple-600 to-indigo-650", "icon": "👑", "desc": "Earned by achieving 500+ total XP."})
    if xp >= 200:
        badges.append({"name": "Knowledge Seeker", "color": "from-blue-500 to-cyan-500", "icon": "⚡", "desc": "Earned by achieving 200+ total XP."})
    if profile.streak >= 5:
        badges.append({"name": "Streak King", "color": "from-orange-500 to-red-500", "icon": "🔥", "desc": "Maintain a study streak of 5+ consecutive days."})
    if profile.certificates_count >= 1:
        badges.append({"name": "Certified Scholar", "color": "from-emerald-500 to-teal-500", "icon": "🎓", "desc": "Earned by completing 100% of any course syllabus."})
        
    all_achievements = [
        {"name": "Novice Learner", "color": "from-gray-500 to-slate-500", "icon": "🌱", "desc": "Welcome badge for registration.", "unlocked": True},
        {"name": "Knowledge Seeker", "color": "from-blue-500 to-cyan-500", "icon": "⚡", "desc": "Earned by achieving 200+ total XP.", "unlocked": xp >= 200},
        {"name": "AI Grandmaster", "color": "from-purple-600 to-indigo-650", "icon": "👑", "desc": "Earned by achieving 500+ total XP.", "unlocked": xp >= 500},
        {"name": "Streak King", "color": "from-orange-500 to-red-500", "icon": "🔥", "desc": "Maintain a study streak of 5+ consecutive days.", "unlocked": profile.streak >= 5},
        {"name": "Certified Scholar", "color": "from-emerald-500 to-teal-500", "icon": "🎓", "desc": "Earned by completing 100% of any course syllabus.", "unlocked": profile.certificates_count >= 1}
    ]
    
    return render(request, 'core/quests.html', {
        'level': level,
        'xp_in_level': xp_in_level,
        'xp_to_next': xp_to_next,
        'badges': badges,
        'all_achievements': all_achievements,
        'completed_today': completed_today
    })


@login_required
def global_forum(request):
    # Fetch posts across all courses
    posts = DiscussionPost.objects.all().order_by('-created_at')
    
    query = request.GET.get('q', '').strip()
    if query:
        posts = posts.filter(title__icontains=query) | posts.filter(content__icontains=query)
        
    return render(request, 'core/global_forum.html', {
        'posts': posts,
        'q': query
    })


@login_required
def create_global_post(request):
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        content = request.POST.get('content', '').strip()
        
        if not title or not content:
            messages.error(request, "Post title and content are required.")
            return redirect('global_forum')
            
        # Create or fetch general course representation
        general_course, _ = Course.objects.get_or_create(
            title="Global Lounge & Help Forum",
            defaults={
                'description': "General discussion forum for LMS learners to ask questions, share resources, and interact.",
                'category': 'General',
                'difficulty_level': 'beginner',
                'instructor': User.objects.filter(is_superuser=True).first() or request.user,
                'duration': 0
            }
        )
        
        # Create the post
        DiscussionPost.objects.create(
            course=general_course,
            author=request.user,
            title=title,
            content=content
        )
        
        # Award 5 XP points for post creation
        profile = request.user.profile
        profile.xp_points += 5
        profile.save()
        
        messages.success(request, "Forum post created successfully! +5 XP awarded!")
        
    return redirect('global_forum')


@login_required
def add_lesson_comment(request, course_id, lesson_id):
    course = get_object_or_400(Course, id=course_id)
    lesson = get_object_or_400(Lesson, id=lesson_id, course=course)
    
    if request.method == 'POST':
        content = request.POST.get('content', '').strip()
        if content:
            LessonComment.objects.create(
                lesson=lesson,
                author=request.user,
                content=content
            )
            # Award 2 XP points
            profile = request.user.profile
            profile.xp_points += 2
            profile.save()
            messages.success(request, "Comment posted successfully! +2 XP awarded.")
        else:
            messages.error(request, "Comment content cannot be empty.")
            
    return redirect('learn_course', course_id=course.id, lesson_id=lesson.id)


@login_required
@csrf_exempt
def complete_quest_ajax(request):
    if request.method == 'POST':
        try:
            data = json.loads(request.body)
            quest_key = data.get('quest_key')
        except json.JSONDecodeError:
            quest_key = request.POST.get('quest_key')
            
        if not quest_key:
            return JsonResponse({'success': False, 'error': 'Missing quest key.'})
            
        # Map quest key to XP points
        xp_map = {
            'pomodoro_focus': 20,
            'flashcard_review': 15,
            'syllabus_completion': 30,
            'quiz_assessment': 50
        }
        
        if quest_key not in xp_map:
            return JsonResponse({'success': False, 'error': 'Invalid quest key.'})
            
        today = timezone.now().date()
        
        # Check if already completed today
        completion, created = DailyQuestCompletion.objects.get_or_create(
            user=request.user,
            quest_key=quest_key,
            completed_date=today
        )
        
        if not created:
            return JsonResponse({'success': False, 'error': 'Quest already completed today.'})
            
        # Award XP
        profile = request.user.profile
        profile.xp_points += xp_map[quest_key]
        profile.save()
        
        return JsonResponse({
            'success': True,
            'xp_awarded': xp_map[quest_key],
            'total_xp': profile.xp_points
        })
        
    return JsonResponse({'success': False, 'error': 'Only POST method is allowed.'})
