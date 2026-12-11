# billing/serializers.py
from rest_framework import serializers

from .models import Subscription
from .plans import (
    INTERVAL_LABELS, TRIAL, TRIAL_INVOICE_LIMIT, get_effective_plan, get_usage, has_live_card_subscription,
    invoice_month_bounds, is_checkout_pending,
)


class SubscriptionStatusSerializer(serializers.Serializer):
    """
    Read-only. Keys are snake_case here and the camel-case renderer turns them
    into plan, status, limits, usage, trialInvoicesLeft and so on. A null limit
    means unlimited. days_left_in_trial and trial_ends_at are always null now,
    kept so older mobile builds hide their date countdown.
    """

    def to_representation(self, sub):
        business = self.context.get('business') or sub.business
        plan = get_effective_plan(business)
        _, resets_at = invoice_month_bounds()

        status = sub.status
        if status == Subscription.Status.TRIALING and plan.tier != TRIAL:
            status = Subscription.Status.ACTIVE  # trial used up, the daily job has not saved it yet

        interval = sub.billing_interval or None
        return {
            'plan': plan.tier,
            'plan_name': plan.name,
            'status': status,
            'billing_interval': interval,
            'billing_interval_label': INTERVAL_LABELS.get(interval) if interval else None,
            'billing_method': sub.billing_method or None,
            'limits': plan.limits,
            'usage': get_usage(business),
            'features': plan.features,
            'trial_invoices_left': plan.trial_invoices_left,
            'trial_invoice_limit': TRIAL_INVOICE_LIMIT,
            'days_left_in_trial': None,
            'trial_ends_at': None,
            'current_period_end': sub.current_period_end,
            'cancel_at_period_end': sub.cancel_at_period_end,
            'checkout_pending': is_checkout_pending(sub),
            'can_purchase': not has_live_card_subscription(sub) and not is_checkout_pending(sub),
            'invoices_reset_at': resets_at,
        }