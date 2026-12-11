# billing/admin.py
from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html
from .models import Subscription
from .plan_switch import switch_plan
from .services import BillingError


class SwitchPlanForm(forms.Form):
    tier = forms.ChoiceField(label='New plan', choices=Subscription.PlanTier.choices)
    days = forms.IntegerField(
        label='Days (paid plans only)', required=False, min_value=1, max_value=3650,
        help_text='Leave blank for no end date.',
    )


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ['business_name', 'plan_tier', 'status', 'paystack_flag',
                     'current_period_end', 'cancel_at_period_end', 'updated_at', 'switch_button']
    list_filter = ['status', 'plan_tier', 'cancel_at_period_end']
    search_fields = ['business__name', 'business__owner__email', 'paystack_customer_code', 'paystack_subscription_code']
    readonly_fields = ['id', 'created_at', 'updated_at', 'plan_tier', 'status', 'switch_button']
    autocomplete_fields = ['business']

    fieldsets = (
        (None, {'fields': ('business', 'plan_tier', 'status', 'switch_button')}),
        ('Paystack (live — edits here do NOT sync to Paystack, and the next webhook will overwrite this section)', {
            'fields': ('paystack_customer_code', 'paystack_subscription_code', 'paystack_email_token', 'plan_code'),
        }),
        ('Dates', {'fields': ('trial_started_at', 'current_period_end', 'cancel_at_period_end')}),
        ('Meta', {'fields': ('id', 'created_at', 'updated_at')}),
    )

    actions = ['make_active', 'make_grace_period', 'make_canceled']

    @admin.display(description='Business')
    def business_name(self, obj):
        return obj.business.name

    @admin.display(description='Paystack')
    def paystack_flag(self, obj):
        if obj.paystack_subscription_code:
            return format_html('<span style="color:#a05f00;font-weight:600;">⚠ live</span>')
        return format_html('<span style="color:#999;">— none —</span>')

    @admin.display(description='Plan')
    def switch_button(self, obj):
        if obj._state.adding:
            return 'Save first'
        url = reverse('admin:billing_subscription_switch', args=[obj.pk])
        return format_html('<a class="button" href="{}">Switch plan</a>', url)

    def get_urls(self):
        view = self.admin_site.admin_view(self.switch_view)
        return [path('<uuid:pk>/switch-plan/', view, name='billing_subscription_switch')] + super().get_urls()

    def switch_view(self, request, pk):
        sub = get_object_or_404(Subscription, pk=pk)
        if not self.has_change_permission(request, sub):
            raise PermissionDenied
        form = SwitchPlanForm(request.POST or None, initial={'tier': sub.plan_tier})
        if request.method == 'POST' and form.is_valid():
            try:
                switch_plan(sub, form.cleaned_data['tier'], form.cleaned_data['days'])
            except BillingError as exc:
                self.message_user(request, f'Plan not changed: {exc}', messages.ERROR)
            else:
                self.log_change(request, sub, f"Switched plan to {form.cleaned_data['tier']}")
                self.message_user(request, f'{sub.business.name} switched.')
                return redirect('admin:billing_subscription_changelist')
        context = {**self.admin_site.each_context(request), 'title': f'Switch plan: {sub.business.name}',
                   'sub': sub, 'form': form}
        return TemplateResponse(request, 'admin/billing/switch_plan.html', context)

    @admin.action(description='✅ Set to Active')
    def make_active(self, request, queryset):
        count = queryset.update(status=Subscription.Status.ACTIVE)
        self.message_user(request, f'{count} subscription(s) set to Active.')

    @admin.action(description='⏳ Set to Grace Period (past due, 3 days left)')
    def make_grace_period(self, request, queryset):
        count = 0
        for sub in queryset:
            sub.status = Subscription.Status.PAST_DUE
            sub.current_period_end = timezone.now()
            sub.save(update_fields=['status', 'current_period_end', 'updated_at'])
            count += 1
        self.message_user(request, f'{count} subscription(s) set to Grace Period (locks in ~3 days).')
        
        
    @admin.action(description='🚫 Set to Canceled')
    def make_canceled(self, request, queryset):
        count = queryset.update(status=Subscription.Status.CANCELED)
        self.message_user(request, f'{count} subscription(s) set to Canceled.')
    

    # @admin.action(description='🔒 Set to Expired (locked immediately)')
    # def make_expired(self, request, queryset):
    #     count = queryset.update(status=Subscription.Status.CANCELED)
    #     self.message_user(request, f'{count} subscription(s) set to Expired.')