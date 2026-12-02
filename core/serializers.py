# core/serializers.py
from rest_framework import serializers
# Import the Level model
from core.models import Faculty, Department, CourseArea, Level, Course

class FacultySerializer(serializers.ModelSerializer):
    class Meta:
        model = Faculty
        fields = ['id', 'name']

class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ['id', 'name']

class CourseAreaSerializer(serializers.ModelSerializer):
    class Meta:
        model = CourseArea
        fields = ['id', 'name']

# --- NEW: The missing LevelSerializer ---
class LevelSerializer(serializers.ModelSerializer):
    class Meta:
        model = Level
        fields = ['id', 'name']

class CourseSerializer(serializers.ModelSerializer):
    # Rename fields to match the Flutter app's expectations
    level = serializers.CharField(source='level.name', read_only=True)
    department = serializers.CharField(source='level.department.name', read_only=True)
    faculty = serializers.CharField(source='level.department.faculty.name', read_only=True)
    course_area = serializers.CharField(source='level.course_area.name', read_only=True, allow_null=True)

    # Rename 'code' and 'title' for consistency
    course_code = serializers.CharField(source='code')
    course_title = serializers.CharField(source='title')

    class Meta:
        model = Course
        # Define the fields that the JSON response will include
        fields = [
            'id', # Added for frontend navigation
            'level',
            'semester', # RESTORED: Now that it exists in the model
            'course_code',
            'course_title',
            'course_area',
            'department',
            'faculty',
            'faculty',
        ]

from core.models import ContactMessage

class ContactMessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContactMessage
        fields = '__all__'
        read_only_fields = ['user', 'created_at']


from core.models import CampusLocation

class CampusLocationSerializer(serializers.ModelSerializer):
    category_display = serializers.CharField(source='get_category_display', read_only=True)
    
    class Meta:
        model = CampusLocation
        fields = ['id', 'name', 'category', 'category_display', 'latitude', 'longitude', 'description']

from core.models import GlobalPrompt

class GlobalPromptSerializer(serializers.ModelSerializer):
    class Meta:
        model = GlobalPrompt
        fields = '__all__'
