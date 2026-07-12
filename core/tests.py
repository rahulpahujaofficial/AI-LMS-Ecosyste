from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth.models import User
from django.utils import timezone
from core.models import UserProfile, Course, Lesson, Quiz, Question, Enrollment, Assignment, AssignmentSubmission, Flashcard

class LMSAppTestCase(TestCase):
    def setUp(self):
        # 1. Initialize Client
        self.client = Client()
        
        # 2. Create Users
        self.student_user = User.objects.create_user(username='test_student', password='testpassword123')
        self.instructor_user = User.objects.create_user(username='test_instructor', password='testpassword123')
        
        # Profile signals auto-create profiles, let's configure roles
        self.student_user.profile.role = 'student'
        self.student_user.profile.save()
        
        self.instructor_user.profile.role = 'instructor'
        self.instructor_user.profile.save()
        
        # 3. Create Course
        self.course = Course.objects.create(
            instructor=self.instructor_user,
            title="Introduction to Django and AI",
            description="Learn django MVT and Gemini client integrations.",
            category="AI Web Apps",
            difficulty_level="beginner",
            duration=5,
            price=0.00
        )
        
        # 4. Create Lesson
        self.lesson = Lesson.objects.create(
            course=self.course,
            title="Lesson 1: Hello Django",
            content="Django is a rapid web framework built in Python.",
            order=1
        )
        
        # 5. Create Quiz & Question
        self.quiz = Quiz.objects.create(course=self.course, title="Core Quiz")
        self.question = Question.objects.create(
            quiz=self.quiz,
            question_text="What language does Django use?",
            option_a="Java",
            option_b="JavaScript",
            option_c="Python",
            option_d="C++",
            correct_option="C",
            explanation="Django is a high-level Python web framework."
        )

        # 6. Create Assignment
        self.assignment = Assignment.objects.create(
            course=self.course,
            title="Django ORM Basics",
            description="Write a snippet demonstrating filtering items.",
            max_score=100,
            deadline=timezone.now() + timezone.timedelta(days=2)
        )

    def test_landing_page(self):
        """Verify the homepage responds with HTTP 200 and displays featured courses."""
        response = self.client.get(reverse('home'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Introduction to Django and AI")

    def test_user_authentication(self):
        """Verify registration, login, and redirection flows work correctly."""
        # Test Registration
        register_url = reverse('register')
        reg_response = self.client.post(register_url, {
            'username': 'new_learner',
            'email': 'new@example.com',
            'password': 'newpassword123',
            'role': 'student'
        })
        self.assertEqual(reg_response.status_code, 302) # Redirects to login
        self.assertTrue(User.objects.filter(username='new_learner').exists())
        
        # Test Login
        login_url = reverse('login')
        login_response = self.client.post(login_url, {
            'username': 'test_student',
            'password': 'testpassword123'
        })
        self.assertEqual(login_response.status_code, 302) # Redirects to dashboard

    def test_student_dashboard_renders(self):
        """Verify dashboard renders and shows student progress stats."""
        self.client.login(username='test_student', password='testpassword123')
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Student Dashboard")

    def test_course_enrollment(self):
        """Verify that a student can enroll in a course."""
        self.client.login(username='test_student', password='testpassword123')
        enroll_url = reverse('enroll_course', args=[self.course.id])
        response = self.client.get(enroll_url)
        self.assertEqual(response.status_code, 302) # Redirects to learn index page
        self.assertTrue(Enrollment.objects.filter(student=self.student_user, course=self.course).exists())

    def test_quiz_submission_and_scoring(self):
        """Verify that taking a quiz grades answers and awards XP points."""
        # Enroll first
        Enrollment.objects.create(student=self.student_user, course=self.course)
        self.client.login(username='test_student', password='testpassword123')
        
        take_quiz_url = reverse('take_quiz', args=[self.course.id, self.quiz.id])
        # Post answer
        post_data = {
            f"q_{self.question.id}": "C" # Correct answer
        }
        response = self.client.post(take_quiz_url, post_data)
        self.assertEqual(response.status_code, 200) # Renders results page
        self.assertContains(response, "Score")
        self.assertContains(response, "1 / 1") # 100% score

        # Verify XP awarded (100% score gets quiz score + bonus = 50 XP + 20 XP bonus = 70 XP total)
        self.student_user.profile.refresh_from_db()
        self.assertGreater(self.student_user.profile.xp_points, 0)

    def test_ai_chatbot_ajax_endpoint(self):
        """Verify AJAX tutor chat endpoint responds with valid JSON answers."""
        Enrollment.objects.create(student=self.student_user, course=self.course)
        self.client.login(username='test_student', password='testpassword123')
        
        chat_url = reverse('ai_chat_ajax', args=[self.course.id])
        post_data = {
            'message': 'Tell me about templates.',
            'lesson_id': self.lesson.id
        }
        response = self.client.post(chat_url, post_data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Content-Type'], 'application/json')
        
        data = response.json()
        self.assertEqual(data['status'], 'success')
        self.assertIn('response', data)
        # Should return simulated answer since we don't have active API keys in unit tests
        self.assertIsNotNone(data['response'])

    def test_create_course_ai_instructor(self):
        """Verify that an instructor can generate a course and lessons using AI and redirects to add_lesson."""
        self.client.login(username='test_instructor', password='testpassword123')
        ai_create_url = reverse('create_course_ai')
        
        post_data = {
            'topic': 'Rust Systems Programming'
        }
        
        response = self.client.post(ai_create_url, post_data)
        
        # Verify redirect to add_lesson
        self.assertEqual(response.status_code, 302)
        self.assertIn('add-lesson', response.url)
        
        # Check database instances
        course = Course.objects.filter(instructor=self.instructor_user, title__icontains='Rust').first()
        self.assertIsNotNone(course)
        
        lessons = Lesson.objects.filter(course=course)
        self.assertEqual(lessons.count(), 3)
        self.assertEqual(lessons.first().title, "Chapter 1: Foundations of Rust Systems Programming")

    def test_create_course_ai_student(self):
        """Verify that a student can generate a personal study course and is automatically enrolled."""
        self.client.login(username='test_student', password='testpassword123')
        ai_create_url = reverse('create_course_ai')
        
        post_data = {
            'topic': 'Quantum Computing basics'
        }
        
        response = self.client.post(ai_create_url, post_data)
        
        # Check if course was created under the virtual 'ai_tutor' user
        course = Course.objects.filter(title__icontains='Quantum').first()
        self.assertIsNotNone(course)
        self.assertEqual(course.instructor.username, 'ai_tutor')
        
        # Check automatic enrollment of student in the course
        self.assertTrue(Enrollment.objects.filter(student=self.student_user, course=course).exists())
        
        # Verify redirect directly to classroom learn room
        self.assertEqual(response.status_code, 302)
        self.assertIn('learn', response.url)
        
        lessons = Lesson.objects.filter(course=course)
        self.assertEqual(lessons.count(), 3)

        # Verify flashcards, quizzes, and assignments were generated
        self.assertGreater(Flashcard.objects.filter(course=course).count(), 0)
        self.assertGreater(Quiz.objects.filter(course=course).count(), 0)
        self.assertGreater(Assignment.objects.filter(course=course).count(), 0)

    def test_student_can_generate_quiz_on_ai_tutor_course(self):
        """Verify student can generate an AI quiz for a course taught by ai_tutor, but not other courses."""
        # AI Tutor User Setup
        ai_tutor, _ = User.objects.get_or_create(
            username='ai_tutor',
            defaults={'email': 'ai_tutor@lms.com', 'first_name': 'AI', 'last_name': 'Tutor'}
        )
        # AI Tutor Course
        ai_course = Course.objects.create(
            instructor=ai_tutor,
            title="AI Tutor Course",
            description="Taught by virtual AI",
            category="AI",
            difficulty_level="beginner"
        )
        Lesson.objects.create(course=ai_course, title="Lesson 1", content="Intro content", order=1)
        Enrollment.objects.create(student=self.student_user, course=ai_course)
        
        self.client.login(username='test_student', password='testpassword123')
        create_quiz_url = reverse('create_ai_quiz', args=[ai_course.id])
        
        # Get page should render successfully (HTTP 200)
        response = self.client.get(create_quiz_url)
        self.assertEqual(response.status_code, 200)
        
        # Post request to generate quiz should succeed and redirect
        post_response = self.client.post(create_quiz_url, {
            'title': 'Student Generated Quiz',
            'num_questions': 3
        })
        self.assertEqual(post_response.status_code, 302)
        self.assertTrue(Quiz.objects.filter(course=ai_course, title='Student Generated Quiz').exists())

        # Non-AI Tutor Course (Taught by instructor_user)
        other_course = Course.objects.create(
            instructor=self.instructor_user,
            title="Instructor Course",
            description="Taught by human",
            category="CS",
            difficulty_level="beginner"
        )
        Lesson.objects.create(course=other_course, title="Lesson 1", content="Intro content", order=1)
        Enrollment.objects.create(student=self.student_user, course=other_course)
        
        other_quiz_url = reverse('create_ai_quiz', args=[other_course.id])
        # Student should be redirected / forbidden
        response2 = self.client.get(other_quiz_url)
        self.assertEqual(response2.status_code, 302) # Redirects to dashboard with error message

    def test_privacy_policy_page(self):
        """Verify the Privacy Policy page responds with HTTP 200."""
        response = self.client.get(reverse('privacy_policy'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Privacy Policy")

    def test_terms_of_service_page(self):
        """Verify the Terms of Service page responds with HTTP 200."""
        response = self.client.get(reverse('terms_of_service'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Terms of Service")

    def test_support_page(self):
        """Verify the Support page renders and ticket submission redirects."""
        response = self.client.get(reverse('support'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Support Desk")

        # Test form submission
        post_response = self.client.post(reverse('support'), {
            'contact_name': 'tester',
            'contact_email': 'tester@example.com',
            'category': 'technical',
            'description': 'Test support description text.'
        })
        self.assertEqual(post_response.status_code, 302) # Redirects to support with success message

    def test_edit_course(self):
        """Verify that instructors can edit course details and upload a course thumbnail."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.login(username='test_instructor', password='testpassword123')
        
        # Get edit page
        edit_url = reverse('edit_course', args=[self.course.id])
        response = self.client.get(edit_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Edit Course Specifications")
        
        # Prepare mock file for thumbnail
        small_gif = (
            b'\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x00\x00\x00\x21\xf9'
            b'\x04\x01\x0a\x00\x01\x00\x2c\x00\x00\x00\x00\x01\x00\x01\x00'
            b'\x00\x02\x02\x4c\x01\x00\x3b'
        )
        uploaded_thumb = SimpleUploadedFile('test_thumbnail.gif', small_gif, content_type='image/gif')
        
        post_data = {
            'title': 'Updated Django & AI Course',
            'description': 'An updated course description.',
            'category': 'AI Advanced',
            'difficulty_level': 'intermediate',
            'duration': 15,
            'price': 49.99,
            'thumbnail': uploaded_thumb
        }
        
        # Post update
        post_response = self.client.post(edit_url, post_data)
        self.assertEqual(post_response.status_code, 302)
        
        # Verify db model updated
        self.course.refresh_from_db()
        self.assertEqual(self.course.title, 'Updated Django & AI Course')
        self.assertEqual(self.course.duration, 15)
        self.assertTrue(self.course.thumbnail.name.endswith('test_thumbnail.gif'))
