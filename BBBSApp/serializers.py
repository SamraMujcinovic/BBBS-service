import strgen
from rest_framework import serializers
from rest_framework_bulk import BulkSerializerMixin
from rest_framework_simplejwt.exceptions import InvalidToken

from rest_framework_simplejwt.serializers import TokenRefreshSerializer

from django.db.transaction import atomic

from .utilis import CURRENT_DATE, isUserAdmin
from django.core.mail import send_mail

from django.contrib.auth.models import User, Group
from .models import (
    Form,
    Organisation,
    City,
    Coordinator,
    Volunteer,
    Child,
    Coordinator_Organisation_City,
    Volunteer_Organisation_City,
    Child_Organisation_City,
    Mentoring_Reason,
    Mentoring_Reason_Category,
    Developmental_Difficulties,
    Hang_Out_Place,
    Activities,
    Activity_Category,
    Bill
)


def validateField(data, field):
    if data.get(field, None) is None or len(data[field]) < 1:
        raise serializers.ValidationError({field: "Field is required"})

    return data


class ChoiceField(serializers.ChoiceField):
    def to_representation(self, obj):
        if obj == '' and self.allow_blank:
            return obj
        return self._choices[obj]

    def to_internal_value(self, data):
        # To support inserts with the value
        if data == '' and self.allow_blank:
            return ''

        for key, val in self._choices.items():
            if val == data:
                return key
        self.fail('invalid_choice', input=data)


def saveUser(validated_data):
    random_password = strgen.StringGenerator("[\w\d]{10}").render()

    newUser = User.objects.create(
        first_name=validated_data["user"]["first_name"],
        last_name=validated_data["user"]["last_name"],
        email=validated_data["user"]["email"],
        # set email as username (can be changed later),
        # but User model has to have username!!
        # https://stackoverflow.com/questions/32455744/set-optional-username-django-user#:~:text=auth%20you%20can't%20make,create%20a%20username%20from%20email.
        username=validated_data["user"]["email"],
    )
    newUser.set_password(random_password)

    newUser.save()

    app_link = "https://bbbs-ui.vercel.app"

    emailMessage = (
            "Dobrodošli u organizaciju 'Stariji brat, starija sestra'.\n\nU nastavku E-maila možete pronaći svoje pristupne podatke.\n\nKorisničko ime: "
            + newUser.username
            + "\nLozinka: "
            + random_password
            + "\n\n"
            + "Aplikacija je dostupna na linku: "
            + app_link
    )

    send_mail(
        "Korisnički podaci",
        emailMessage,
        None,
        [newUser.email, 'info@mentorstvo.ba'],
        fail_silently=False,
    )

    return newUser


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "first_name", "last_name", "email")


class Organisation_Serializer(serializers.ModelSerializer):
    class Meta:
        model = Organisation
        fields = ("name", "id")

    @atomic  # used as transactional
    def create(self, validated_data):
        new_organisation = Organisation.objects.create(
            name=validated_data["name"]
        )
        new_organisation.save()

        return new_organisation


class City_Serializer(serializers.ModelSerializer):
    class Meta:
        model = City
        fields = ("name", "id")


class CoordinatorSerializer(BulkSerializerMixin, serializers.ModelSerializer):
    user = UserSerializer()
    # https://stackoverflow.com/questions/51425977/django-rest-framework-serializer-field-is-required-even-when-required-false
    coordinator_organisation = Organisation_Serializer(many=True, read_only=False)
    coordinator_city = City_Serializer(many=True, read_only=False)

    class Meta:
        model = Coordinator
        # So if you don't want to use the __all__ value,
        # but you only have 1 value in your model,
        # you need to make sure there is a comma , in the fields section:
        # https://stackoverflow.com/questions/31595217/django-rest-framework-serializer-class-meta
        fields = ("id", "user", "coordinator_organisation", "coordinator_city")

    def to_representation(self, instance):
        return super(CoordinatorSerializer, self).to_representation(instance)

    def validate(self, data):
        validateField(data, "coordinator_organisation")
        validateField(data, "coordinator_city")
        if data.get("reflection") and len(data.get("reflection").split()) > 100:
            raise serializers.ValidationError("Maksimalno 100 riječi.")

        return data


    @atomic  # used as transactional
    def create(self, validated_data):
        new_user = saveUser(validated_data)
        new_coordinator = Coordinator.objects.create(user=new_user)
        new_coordinator.save()

        organisation_name = (list(validated_data["coordinator_organisation"][0].items())[0])[1]
        city_name = (list(validated_data["coordinator_city"][0].items())[0])[1]

        organisation_city = Coordinator_Organisation_City.objects.create(
            organisation=Organisation.objects.get(name=organisation_name),
            city=City.objects.get(name=city_name),
            coordinator=new_coordinator,
        )
        organisation_city.save()

        # add coordinator to coordinator group
        coordinator_group = Group.objects.get(name="coordinator")
        coordinator_group.user_set.add(new_user)

        return new_coordinator

    def update(self, instance, validated_data):
        user = instance.user
        user.first_name = validated_data["user"]["first_name"]
        user.last_name = validated_data["user"]["last_name"]
        user.save()

        organisation_name = (list(validated_data["coordinator_organisation"][0].items())[0])[1]
        city_name = (list(validated_data["coordinator_city"][0].items())[0])[1]
        organisation = Organisation.objects.filter(name=organisation_name).first()
        city = City.objects.filter(name=city_name).first()

        organisation_city = Coordinator_Organisation_City.objects.filter(
            coordinator_id=instance.id,
        ).first()
        organisation_city.organisation = organisation
        organisation_city.city = city
        organisation_city.save()

        instance.save()
        return instance


class VolunteerSerializer(serializers.ModelSerializer):
    user = UserSerializer()
    gender = ChoiceField(choices=Volunteer.GENDER)
    education_level = ChoiceField(choices=Volunteer.EDUCATION_LEVEL)
    employment_status = ChoiceField(choices=Volunteer.EMPLOYMENT_STATUS)
    faculty_department = ChoiceField(choices=Volunteer.FACULTY_DEPARTMENT)
    child = serializers.CharField(source='child.code', required=False)
    birth_date = serializers.DateField(format="%d.%m.%Y", input_formats=["%d.%m.%Y"])

    class Meta:
        model = Volunteer
        read_only_fields = ("id", "child", "registration_date")
        fields = (
            "id",
            "user",
            "gender",
            "birth_date",
            "phone_number",
            "education_level",
            "faculty_department",
            "faculty_other_department",
            "employment_status",
            "good_conduct_certificate",
            "status",
            "registration_date",
            "reflection",
            "coordinator",
            "volunteer_organisation",
            "volunteer_city",
            "child"
        )

    def to_representation(self, instance):
        self.fields["coordinator"] = CoordinatorSerializer(read_only=True)
        self.fields["volunteer_organisation"] = Organisation_Serializer(many=True, read_only=True, required=False)
        self.fields["volunteer_city"] = City_Serializer(many=True, read_only=True, required=False)
        return super(VolunteerSerializer, self).to_representation(instance)


    @atomic  # used as transactional
    def create(self, validated_data):
        new_user = saveUser(validated_data)
        # add volunteer to volunteer group
        volunteer_group = Group.objects.get(name="volunteer")
        volunteer_group.user_set.add(new_user)
        new_user.groups.add(volunteer_group)
        new_user.save()

        gender = validated_data["gender"]
        birth_date = validated_data["birth_date"]
        phone_number = validated_data["phone_number"]
        education_level = validated_data["education_level"]
        faculty_department = validated_data["faculty_department"]
        faculty_other_department = validated_data["faculty_other_department"]
        employment_status = validated_data["employment_status"]
        good_conduct_certificate = validated_data["good_conduct_certificate"]
        status = validated_data["status"]
        reflection = validated_data.get("reflection")

        new_volunteer = Volunteer.objects.create(
            user=new_user,
            gender=gender,
            birth_date=birth_date,
            phone_number=phone_number,
            education_level=education_level,
            faculty_department=faculty_department,
            faculty_other_department=faculty_other_department,
            employment_status=employment_status,
            good_conduct_certificate=good_conduct_certificate,
            status=status,
            registration_date=CURRENT_DATE,
            reflection=reflection
        )
        new_volunteer.save()

        current_user = self.context["request"].user
        if isUserAdmin(current_user):
            # allow admin users to choose coordinator
            coordinator = validated_data["coordinator"]
            new_volunteer.coordinator = coordinator
        else:
            # if currently logged-in user is coordinator and he adds volunteer
            # then set currently logged-in user as volunteer coordinator
            coordinator = Coordinator.objects.filter(user_id=current_user.id).first()
            new_volunteer.coordinator = coordinator

        # volunteers city and organisation should be same as coordinators
        organisation_city = Volunteer_Organisation_City.objects.create(
            organisation=coordinator.coordinator_organisation.first(),
            city=coordinator.coordinator_city.first(),
            volunteer=new_volunteer,
        )
        organisation_city.save()

        new_volunteer.save()

        return new_volunteer

    def update(self, instance, validated_data):
        user = instance.user
        user.first_name = validated_data["user"]["first_name"]
        user.last_name = validated_data["user"]["last_name"]
        user.save()

        instance.birth_date = validated_data["birth_date"]
        instance.phone_number = validated_data["phone_number"]
        instance.education_level = validated_data["education_level"]
        instance.faculty_department = validated_data["faculty_department"]
        instance.faculty_other_department = validated_data["faculty_other_department"]
        instance.employment_status = validated_data["employment_status"]
        instance.good_conduct_certificate = validated_data["good_conduct_certificate"]
        instance.status = validated_data["status"]
        instance.reflection = validated_data.get("reflection")

        current_user = self.context["request"].user
        if isUserAdmin(current_user):
            # allow admin users to choose coordinator
            coordinator = validated_data["coordinator"]
            instance.coordinator = coordinator

            organisation_city = Volunteer_Organisation_City.objects.filter(volunteer_id=instance.id).first()
            organisation_city.organisation = coordinator.coordinator_organisation.first()
            organisation_city.city = coordinator.coordinator_city.first()
            organisation_city.save()

            try:
                volunteer_child = instance.child
            except:
                volunteer_child = None
            if volunteer_child is not None:
                if volunteer_child.child_organisation != organisation_city.organisation or \
                        volunteer_child.child_city != organisation_city.city or \
                            instance.status == False:
                    # if volunteers organisation or city or status changed, remove child from that volunteer
                    instance.child = None
                    volunteer_child.volunteer = None
                    volunteer_child.save()

        instance.save()
        return instance


    def get(self, pk):
        volunteer_details = Volunteer.objects.get(pk=pk)

        serializer = VolunteerSerializer(volunteer_details)
        return serializer.data


class MentoringReasonCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Mentoring_Reason_Category
        fields = ("id","name")


class MentoringReasonSerializer(serializers.ModelSerializer):
    category = MentoringReasonCategorySerializer()
    class Meta:
        model = Mentoring_Reason
        fields = ("id", "name", "category")


class Developmental_DifficultiesSerializer(serializers.ModelSerializer):
    class Meta:
        model = Developmental_Difficulties
        fields = ("id", "name")


class ChildSerializer(serializers.ModelSerializer):
    id = serializers.ReadOnlyField()
    gender = ChoiceField(choices=Child.GENDER)
    school_status = ChoiceField(choices=Child.SCHOOL_STATUS)
    family_model = ChoiceField(choices=Child.FAMILY_MODEL)
    birth_date = serializers.DateField(format="%d.%m.%Y", input_formats=["%d.%m.%Y"])
    status = ChoiceField(choices=Child.STATUS)

    class Meta:
        model = Child
        read_only_fields = ("id",)
        fields = (
            "id",
            "code",
            "gender",
            "birth_date",
            "school_status",
            "developmental_difficulties",
            "family_model",
            "mentoring_reason",
            "status",
            "guardian_consent",
            "vaccination_status",
            "health_difficulties",
            "active_pup",
            "passive_pup",
            "something_else",
            "child_potential",
            "coordinator",
            "volunteer",
            "child_organisation",
            "child_city",
            "reflection"
        )
        extra_kwargs = {
            "first_name": {"write_only": True},
            "last_name": {"write_only": True},
        }

    def to_representation(self, instance):
        self.fields["coordinator"] = CoordinatorSerializer(read_only=True)
        self.fields["volunteer"] = VolunteerSerializer(read_only=True)
        self.fields["child_organisation"] = Organisation_Serializer(many=True, read_only=True)
        self.fields["child_city"] = City_Serializer(many=True, read_only=True)
        self.fields["mentoring_reason"] = MentoringReasonSerializer(many=True, read_only=True)
        self.fields["developmental_difficulties"] = Developmental_DifficultiesSerializer(many=True, read_only=True)
        return super(ChildSerializer, self).to_representation(instance)

    def validate(self, data):
        if len(data["mentoring_reason"]) > 5:
            raise serializers.ValidationError(
                {"mentoring_reason": "To many options selected"}
            )

        if data.get("reflection") and len(data.get("reflection").split()) > 100:
            raise serializers.ValidationError("Maksimalno 100 riječi.")

        return data

    @atomic  # used as transactional
    def create(self, validated_data):
        code = validated_data["code"]
        first_name = code
        last_name = code
        gender = validated_data["gender"]
        birth_date = validated_data["birth_date"]
        school_status = validated_data["school_status"]
        status = validated_data["status"]
        developmental_difficulties = validated_data["developmental_difficulties"]
        family_model = validated_data["family_model"]
        mentoring_reason = validated_data["mentoring_reason"]
        guardian_consent = validated_data["guardian_consent"]
        vaccination_status = validated_data["vaccination_status"]
        health_difficulties = validated_data["health_difficulties"] if validated_data["health_difficulties"] is not None else None
        active_pup = validated_data["active_pup"]
        passive_pup = validated_data["passive_pup"]
        child_potential = validated_data["child_potential"]
        something_else = validated_data["something_else"]
        volunteer = validated_data.get("volunteer", None)
        reflection = validated_data.get("reflection", None)
        new_child = Child.objects.create(
            first_name=first_name,
            last_name=last_name,
            code=code,
            gender=gender,
            birth_date=birth_date,
            school_status=school_status,
            family_model=family_model,
            status=status,
            guardian_consent=guardian_consent,
            vaccination_status=vaccination_status,
            health_difficulties=health_difficulties,
            active_pup=active_pup,
            passive_pup=passive_pup,
            child_potential=child_potential,
            something_else=something_else,
            volunteer=volunteer,
            reflection=reflection
        )
        new_child.save()

        # set coordinator
        current_user = self.context["request"].user
        if isUserAdmin(current_user):
            # allow admin to choose organisation and city for child
            coordinator = validated_data.get("coordinator", None)
            new_child.coordinator = coordinator
        else:
            # if currently logged-in user is coordinator and he adds child
            coordinator = Coordinator.objects.filter(user_id=current_user.id).first()
            new_child.coordinator = coordinator

        # then set currently logged-in users organisation and city as childs organisation and city
        organisation_city = Child_Organisation_City.objects.create(
            organisation=coordinator.coordinator_organisation.first(),
            city=coordinator.coordinator_city.first(),
            child=new_child,
        )
        organisation_city.save()

        # new_child.code = generateChildCode(new_child)
        new_child.save()

        new_child.developmental_difficulties.set(developmental_difficulties)
        new_child.mentoring_reason.set(mentoring_reason)

        return new_child

    def get(self, pk):
        child_details = Child.objects.get(pk=pk)

        serializer = ChildSerializer(child_details)
        return serializer.data

    def update(self, instance, validated_data):
        instance.birth_date = validated_data["birth_date"]
        instance.school_status = validated_data["school_status"]
        instance.developmental_difficulties.set(validated_data["developmental_difficulties"])
        instance.family_model = validated_data["family_model"]
        instance.mentoring_reason.set(validated_data["mentoring_reason"])
        instance.guardian_consent = validated_data["guardian_consent"]
        instance.vaccination_status = validated_data["vaccination_status"]
        instance.status = validated_data["status"]
        instance.health_difficulties = validated_data["health_difficulties"]
        instance.active_pup = validated_data["active_pup"]
        instance.passive_pup = validated_data["passive_pup"]
        instance.child_potential = validated_data["child_potential"]
        instance.something_else = validated_data["something_else"]
        instance.reflection = validated_data.get("reflection")

        # set coordinator
        current_user = self.context["request"].user
        if isUserAdmin(current_user): # if coordinator is editing the data, keep current coordinator
            # allow admin to choose organisation and city for child
            coordinator = validated_data.get("coordinator", None)
            instance.coordinator = coordinator

            organisation_city = Child_Organisation_City.objects.filter(child_id=instance.id).first()
            organisation_city.organisation = coordinator.coordinator_organisation.first()
            organisation_city.city = coordinator.coordinator_city.first()
            organisation_city.save()


        # update child's volunteer
        instance.volunteer = validated_data.get('volunteer', None)

        if instance.status == "nije aktivan":
            instance.volunteer = None

        instance.save()
        return instance


def generateChildCode(child: Child):
    child_id = len(Child.objects.all())
    if child_id < 10:
        child_id = "0" + str(child_id)

    first_name = child.first_name
    last_name = child.last_name
    child_city_abbreviation = child.child_city.all().first().abbreviation

    last_two_digits_of_current_year = CURRENT_DATE.year % 100
    child_initials = "" + first_name[0].upper() + last_name[0].upper()

    return (
        child_city_abbreviation
        + str(last_two_digits_of_current_year)
        + child_initials
        + str(child_id)
    )


class HangOutPlaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Hang_Out_Place
        fields = ("id", "name")


class ActivityCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Activity_Category
        fields = ("id", "name")


class ActivitiesSerializer(serializers.ModelSerializer):
    activity_category = ActivityCategorySerializer()
    class Meta:
        model = Activities
        fields = ("id", "name", "activity_category")


class BillSerializer(serializers.ModelSerializer):
    class Meta:
        model = Bill
        fields = ['id', 'place', 'amount']


class FormSerializer(serializers.ModelSerializer):
    date = serializers.DateField(format="%d.%m.%Y", input_formats=["%d.%m.%Y"])
    activity_type = ChoiceField(choices=Form.ACTIVITY_TYPE)
    evaluation = ChoiceField(choices=Form.EVALUATION)
    bills = BillSerializer(many=True, required=False)

    class Meta:
        model = Form
        read_only_fields = ("id", "volunteer","duration")
        fields = (
            "id",
            "date",
            "activity_start_time",
            "activity_end_time",
            "duration",
            "activity_type",
            "place",
            "evaluation",
            "activities",
            "description",
            "bills"
        )

    def to_representation(self, instance):
        self.fields["volunteer"] = VolunteerSerializer(read_only=True)
        self.fields["place"] = HangOutPlaceSerializer(many=True, read_only=True)
        self.fields["activities"] = ActivitiesSerializer(many=True, read_only=True)
        self.fields["bills"] = BillSerializer(many=True)
        return super(FormSerializer, self).to_representation(instance)

    def validate(self, data):
        if len(data["place"]) > 3:
            raise serializers.ValidationError({"place": "Too many options selected"})

        if len(data["activities"]) > 6:
            raise serializers.ValidationError(
                {"activities": "Too many options selected"}
            )

        if int(data["activity_start_time"]) == 0:
            raise serializers.ValidationError(
                {"activity_start_time": "Start time cannot be zero(0)"}
            )

        if int(data["activity_end_time"]) == 0:
            raise serializers.ValidationError(
                {"activity_end_time": "End time cannot be zero(0)"}
            )

        if int(data["activity_start_time"]) >= int(data["activity_end_time"]):
            raise serializers.ValidationError(
                {"activity_start_time": "Start time cannot be after end time."}
            )

        for place in data["place"]:
            if place.name == "Ostalo" and data["description"] is None:
                raise serializers.ValidationError(
                    {
                        "place": "Option Ostalo is selected but description is not provided",
                        "description": "Add description for option Ostalo",
                    }
                )

        if data["description"] is not None:
            description_words = data["description"].split()

            if len(description_words) < 50:
                raise serializers.ValidationError(
                    {"description": "Description has to include at least 50 words"}
                )

        return data

    @atomic  # used as transactional
    def create(self, validated_data):
        date = validated_data["date"]
        activity_start_time = validated_data["activity_start_time"]
        activity_end_time = validated_data["activity_end_time"]
        activity_type = validated_data["activity_type"]
        evaluation = validated_data["evaluation"]
        description = validated_data["description"]
        place = validated_data["place"]
        activities = validated_data["activities"]
        current_user = self.context["request"].user
        volunteer = Volunteer.objects.filter(user_id=current_user.id).first()
        bills = validated_data.pop("bills", [])

        duration_in_minutes = activity_end_time - activity_start_time

        new_form = Form.objects.create(
            date=date,
            activity_start_time=activity_start_time,
            activity_end_time=activity_end_time,
            duration=duration_in_minutes/60.,
            activity_type=activity_type,
            evaluation=evaluation,
            description=description,
            volunteer=volunteer,
        )
        new_form.save()

        new_form.place.set(place)
        new_form.activities.set(activities)

        for bill in bills:
            Bill.objects.create(
                form=new_form,
                place=bill["place"],
                amount=bill["amount"],
            )

        return new_form

    def get(self, pk):
        form_details = Form.objects.get(pk=pk)

        serializer = FormSerializer(form_details)
        return serializer.data


class VolunteerHoursSerializer(serializers.Serializer):
    volunteer_user_id = serializers.IntegerField()
    volunteer_first_name = serializers.CharField()
    volunteer_last_name = serializers.CharField()
    volunteer_organisation = serializers.CharField()
    volunteer_city = serializers.CharField()
    volunteer_hours = serializers.FloatField()


class BillListSerializer(serializers.ModelSerializer):
    form_id = serializers.IntegerField(source="form.id", read_only=True)
    form_date = serializers.DateField(source="form.date", format="%d.%m.%Y", read_only=True)
    volunteer_name = serializers.CharField(source="form.volunteer.user.get_full_name", read_only=True)
    organisation_name = serializers.SerializerMethodField()

    class Meta:
        model = Bill
        fields = ("id", "place", "amount", "form_id", "form_date", "volunteer_name", "organisation_name")

    def get_organisation_name(self, obj):
        voc = obj.form.volunteer.volunteer_organisation_city_set.all()
        first = next(iter(voc), None)
        return first.organisation.name if first else None


class CustomTokenRefreshSerializer(TokenRefreshSerializer):
    refresh = None

    def validate(self, attrs):
        attrs['refresh'] = self.context['request'].COOKIES.get('refresh_token')
        if attrs['refresh']:
            return super().validate(attrs)
        else:
            raise InvalidToken('No valid token found in cookie\'refresh_token\'')