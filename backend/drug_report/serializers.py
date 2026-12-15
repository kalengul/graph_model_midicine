from rest_framework import serializers


class DrugReportSerializer(serializers.Serializer):
    """Сериализатор входящего отчёта о лекарственной комбинации."""

    drugs = serializers.ListField(
        child=serializers.CharField(allow_blank=False),
        allow_empty=False,
        help_text='Комбинация препаратов (список строк)',
    )
    
    comment = serializers.CharField(
        required=False,
        allow_blank=True,
        allow_null=True,
        default='Корректно',
        help_text='"Всё верно", "Причина некорректности" или пусто (тогда "Корректно")',
    )

    def validate_drugs(self, value):
        cleaned = [item.strip() for item in value if item.strip()]
        if not cleaned:
            raise serializers.ValidationError(
                'Список препаратов не может быть пустым'
            )
        return cleaned

    def validate_comment(self, value):
        # Если пришел None (из XML) или пустая строка/пробелы (из JSON/XML)
        if value is None or not value.strip():
            return 'Корректно'
        return value.strip()