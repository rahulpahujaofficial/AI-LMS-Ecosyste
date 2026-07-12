import os
import sys
# Add parent directory to sys.path to find lms_project settings
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

import django
from django.utils import timezone
from datetime import timedelta

# Setup Django environment
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'lms_project.settings')
django.setup()

from django.contrib.auth.models import User
from core.models import UserProfile, Course, Lesson, Quiz, Question, Assignment, DiscussionPost

def seed():
    print("Starting database seeding...")
    
    # 1. Create Superuser / Admin
    if not User.objects.filter(username='admin').exists():
        admin = User.objects.create_superuser('admin', 'admin@example.com', 'admin123')
        print("Superuser 'admin' created (password: admin123)")
    else:
        admin = User.objects.get(username='admin')
        
    # 2. Create Instructor
    if not User.objects.filter(username='instructor').exists():
        instructor = User.objects.create_user('instructor', 'instructor@example.com', 'password123')
        print("Instructor 'instructor' created (password: password123)")
    else:
        instructor = User.objects.get(username='instructor')
        
    # 3. Create Student
    if not User.objects.filter(username='student').exists():
        student = User.objects.create_user('student', 'student@example.com', 'password123')
        print("Student 'student' created (password: password123)")
    else:
        student = User.objects.get(username='student')

    # Update Student Profile details
    student_profile = student.profile
    student_profile.bio = "An ambitious student exploring the intersection of full-stack python development and generative AI."
    student_profile.skills = "Python, HTML, CSS"
    student_profile.learning_interests = "Web Development, Artificial Intelligence"
    student_profile.xp_points = 50
    student_profile.streak = 3
    student_profile.save()

    # 4. Create Sample Course
    course, created = Course.objects.get_or_create(
        title="Advanced Python and Django Development",
        defaults={
            'instructor': instructor,
            'description': "Learn to build high-performance, intelligent web applications using Django. This course covers Model-View-Template (MVT) flow, Django ORM, custom signals, REST API development, and how to integrate Google Gemini AI features directly into your projects to build chatbots and autograders.",
            'category': "Web Development",
            'difficulty_level': "intermediate",
            'duration': 12,
            'price': 0.00
        }
    )
    if created:
        print(f"Sample Course '{course.title}' created.")
    else:
        print(f"Sample Course '{course.title}' already exists.")

    # 5. Create Lessons
    lesson1, l1_created = Lesson.objects.get_or_create(
        course=course,
        order=1,
        defaults={
            'title': "Chapter 1: Django Architecture & MVT Flow",
            'content': (
                "Django is a high-level Python web framework that encourages rapid development and clean, pragmatic design.\n\n"
                "Django follows the Model-View-Template (MVT) architecture. This is a slight variation of the traditional Model-View-Controller (MVC) pattern. "
                "In Django, the 'Model' manages database interactions, the 'Template' defines the visual layout (HTML), and the 'View' contains the business logic that "
                "bridges the Model and the Template. \n\n"
                "When a request comes in, Django matches the URL path against defined patterns in urls.py. The request is then passed to the mapped view. "
                "The view handles any necessary database operations through models, renders the corresponding template, and returns an HTTP response to the client's browser."
            )
        }
    )
    if l1_created:
        print("- Lesson 1 created")

    lesson2, l2_created = Lesson.objects.get_or_create(
        course=course,
        order=2,
        defaults={
            'title': "Chapter 2: Master Django ORM & Database Schema Mapping",
            'content': (
                "The Django Object-Relational Mapper (ORM) is a powerful component that allows python developers to query, update, and manage databases "
                "using Python code instead of raw SQL queries. \n\n"
                "Each model class in models.py represents a database table, and each class property represents a column. "
                "When you write python code like 'Course.objects.filter(category=\"Web Development\")', Django's SQL generation compiler translates "
                "this query into optimized SQL statements suitable for the active database engine (SQLite, PostgreSQL, MySQL, etc.). "
                "Django ORM provides robust protection against SQL injection attacks by escaping parameters automatically."
            )
        }
    )
    if l2_created:
        print("- Lesson 2 created")

    lesson3, l3_created = Lesson.objects.get_or_create(
        course=course,
        order=3,
        defaults={
            'title': "Chapter 3: Connecting Google Gemini API to Django Core",
            'content': (
                "Integrating Generative AI models like Gemini Pro can elevate standard web software into cognitive applications.\n\n"
                "Using the official google-generativeai SDK, developers can configure access using their GEMINI_API_KEY. "
                "This allows Django views to make synchronous or asynchronous API requests to Gemini. \n\n"
                "In a Retrieval-Augmented Generation (RAG) system, we pass specific lesson content or context text directly within the prompt "
                "to constrain Gemini's responses. For instance, when a student asks a question about the course, the view queries the database for the active lesson text, "
                "injects it into the prompt, and asks Gemini to act as a focused tutor. This ensures responses are factual, accurate, and relevant."
            )
        }
    )
    if l3_created:
        print("- Lesson 3 created")

    # 6. Create Quiz & Questions
    quiz, qz_created = Quiz.objects.get_or_create(
        course=course,
        title="Django MVT & Database ORM Quiz",
        defaults={
            'created_at': timezone.now()
        }
    )
    if qz_created:
        print(f"- Quiz '{quiz.title}' created")
        
        Question.objects.create(
            quiz=quiz,
            question_text="What architectural pattern does Django utilize to separate concerns?",
            option_a="MVC (Model-View-Controller)",
            option_b="MVVM (Model-View-ViewModel)",
            option_c="MVT (Model-View-Template)",
            option_d="Flux Architecture",
            correct_option="C",
            explanation="Django uses Model-View-Template (MVT). The view fetches data from models and maps them to HTML templates."
        )
        
        Question.objects.create(
            quiz=quiz,
            question_text="Which module manages database migrations and SQL compilation in Django?",
            option_a="SQLAlchemy",
            option_b="Django ORM",
            option_c="Pony ORM",
            option_d="Raw DBAPI Connection",
            correct_option="B",
            explanation="Django's Object-Relational Mapper (ORM) compiles Python model queries into clean, database-specific SQL statements."
        )
        print("  - Added quiz questions")

    # 7. Create Assignment
    assignment, asg_created = Assignment.objects.get_or_create(
        course=course,
        title="Python MVT Application Design Project",
        defaults={
            'description': (
                "Draft a technical explanation (at least 2 paragraphs) of how Django views process incoming HTTP requests and map them to HTML templates. "
                "Mention middleware, urls.py routing, and database queries in your answer. Submit your answer as plain text."
            ),
            'max_score': 100,
            'deadline': timezone.now() + timedelta(days=7)
        }
    )
    if asg_created:
        print(f"- Assignment '{assignment.title}' created")

    # 8. Create Discussion Thread
    DiscussionPost.objects.get_or_create(
        course=course,
        author=student,
        title="Should we chunk our RAG documents?",
        defaults={
            'content': (
                "Hey everyone! I'm studying the connection between django database texts and the Gemini API. "
                "Should we chunk our database lesson contents before sending them as context to Gemini, or is it okay to send the entire lecture text in the prompt? "
                "Let me know your thoughts."
            )
        }
    )
    print("- Discussion post thread created")
    print("Database seeding completed successfully!")

if __name__ == "__main__":
    seed()
