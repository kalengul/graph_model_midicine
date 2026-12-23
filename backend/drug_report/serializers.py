from rest_framework import serializers


class DrugReportSerializer(serializers.Serializer):
    """Сериализатор входящего отчёта о лекарственной комбинации."""

    drugs = serializers.ListField(
        child=serializers.CharField(allow_blank=False),
        allow_empty=False,
        help_text='Комбинация препаратов (список строк)',
    )

    decision = serializers.ChoiceField(
        choices=['agree', 'disagree'],
        required=True,
        help_text='"agree" или "disagree"',
    )

    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        default=None,
        help_text=(
            'Обязателен при decision="disagree". '
            'При decision="agree" можно null (тогда сохраняется "Корректно")'
        ),
    )

    def validate_drugs(self, value):
        cleaned = [item.strip() for item in value if item.strip()]
        if not cleaned:
            raise serializers.ValidationError(
                'Список препаратов не может быть пустым'
            )
        return cleaned

    def validate(self, attrs):
        decision = attrs.get('decision')
        comment = attrs.get('comment')

        if decision == 'disagree':
            if comment is None or not comment.strip():
                raise serializers.ValidationError(
                    {'comment': 'При decision="disagree" поле comment обязательно'}
                )
            attrs['comment'] = comment.strip()

        elif decision == 'agree':
            if comment is None or not comment.strip():
                attrs['comment'] = 'Корректно'
            else:
                attrs['comment'] = comment.strip()

        return attrs