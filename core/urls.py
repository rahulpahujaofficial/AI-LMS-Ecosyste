from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('register/', views.register_user, name='register'),
    path('login/', views.login_user, name='login'),
    path('logout/', views.logout_user, name='logout'),
    path('settings/', views.settings_panel, name='settings_panel'),
    path('dashboard/', views.dashboard, name='dashboard'),
    
    # Courses
    path('course/create/', views.create_course, name='create_course'),
    path('course/create-ai/', views.create_course_ai, name='create_course_ai'),
    path('course/<int:course_id>/add-lesson/', views.add_lesson, name='add_lesson'),
    path('course/<int:course_id>/', views.course_detail, name='course_detail'),
    path('course/<int:course_id>/edit/', views.edit_course, name='edit_course'),
    path('course/<int:course_id>/enroll/', views.enroll_course, name='enroll_course'),
    
    # Study room
    path('course/<int:course_id>/learn/', views.learn_course_index, name='learn_course_index'),
    path('course/<int:course_id>/learn/<int:lesson_id>/', views.learn_course, name='learn_course'),
    path('course/<int:course_id>/learn/<int:lesson_id>/toggle/', views.toggle_lesson_complete, name='toggle_lesson_complete'),
    
    # AI Endpoints
    path('course/<int:course_id>/ai-chat/', views.ai_chat_ajax, name='ai_chat_ajax'),
    path('course/<int:course_id>/quiz/create/', views.create_ai_quiz, name='create_ai_quiz'),
    path('course/<int:course_id>/quiz/<int:quiz_id>/', views.take_quiz, name='take_quiz'),
    
    # Assignments
    path('course/<int:course_id>/assignment/create/', views.create_assignment, name='create_assignment'),
    path('course/<int:course_id>/assignment/<int:assignment_id>/submit/', views.submit_assignment, name='submit_assignment'),
    path('submission/<int:submission_id>/grade/', views.grade_submission, name='grade_submission'),
    
    # Discussion
    path('course/<int:course_id>/forum/post/', views.add_post, name='add_post'),
    path('course/<int:course_id>/forum/post/<int:post_id>/', views.view_post, name='view_post'),
    
    # Gamification & Certs
    path('leaderboard/', views.leaderboard, name='leaderboard'),
    path('certificate/<int:enrollment_id>/', views.view_certificate, name='view_certificate'),
    path('verify-certificate/<int:enrollment_id>/', views.verify_certificate, name='verify_certificate'),
    
    # Static pages
    path('privacy-policy/', views.privacy_policy, name='privacy_policy'),
    path('terms-of-service/', views.terms_of_service, name='terms_of_service'),
    path('support/', views.support, name='support'),
    
    # 5 Major Features
    path('study-space/', views.study_space, name='study_space'),
    path('study-space/ai-chat/', views.study_space_ai_chat, name='study_space_ai_chat'),
    path('flashcards/', views.flashcards_arena, name='flashcards_arena'),
    path('flashcards/generate-ai/', views.generate_flashcards_ai_ajax, name='generate_flashcards_ai_ajax'),
    path('flashcards/deck/<int:course_id>/', views.get_deck_flashcards_ajax, name='get_deck_flashcards_ajax'),
    path('roadmaps/', views.roadmaps, name='roadmaps'),
    path('roadmaps/generate-ai/', views.generate_roadmap_ai_ajax, name='generate_roadmap_ai_ajax'),
    path('roadmaps/milestone/<int:milestone_id>/toggle/', views.toggle_milestone_ajax, name='toggle_milestone_ajax'),
    path('quests/', views.quests, name='quests'),
    path('quests/complete/', views.complete_quest_ajax, name='complete_quest_ajax'),
    path('forums/', views.global_forum, name='global_forum'),
    path('forums/create/', views.create_global_post, name='create_global_post'),
    path('course/<int:course_id>/lesson/<int:lesson_id>/comment/', views.add_lesson_comment, name='add_lesson_comment'),
]
