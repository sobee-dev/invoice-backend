# billing/plan_switch.py
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .models import Subscription
from .plans import BILLING_METHOD_ONE_OFF, PAID_TIERS
from .services import BillingError, _retire_remote_subscription, get_provider


@transaction.atomic
def switch_plan(subscription, tier, days=None):
    """
    Moves a business to any plan by hand. days applies to paid plans only:
    blank means no end date. Raises BillingError, changing nothing, if a card
    subscription that could still charge cannot be cancelled.
    """
    sub = Subscription.objects.select_for_update().get(pk=subscription.pk)
    code, token = sub.paystack_subscription_code, sub.paystack_email_token

    if code and not sub.cancel_at_period_end and sub.status != Subscription.Status.CANCELED:
        if not token:
            raise BillingError('Cancel the card subscription in Paystack first.')
        get_provider().cancel(code, token)
    elif code and token:
        transaction.on_commit(lambda: _retire_remote_subscription(code, token))

    now = timezone.now()
    sub.plan_tier = tier
    sub.status = Subscription.Status.ACTIVE
    sub.billing_interval = ''
    sub.billing_method = ''
    sub.current_period_end = None
    sub.cancel_at_period_end = False
    sub.paystack_subscription_code = None
    sub.paystack_email_token = None
    sub.plan_code = None
    sub.pending_plan_code = None
    sub.pending_checkout_at = None
    sub.last_reminder_sent_at = None

    if tier == Subscription.PlanTier.TRIAL:
        sub.status = Subscription.Status.TRIALING
        sub.trial_started_at = now  # a fresh set of trial invoices
        sub.trial_ends_at = None
    elif tier in PAID_TIERS and days:
        sub.billing_method = BILLING_METHOD_ONE_OFF
        sub.current_period_end = now + timedelta(days=days)
        sub.cancel_at_period_end = True
    sub.save()
    return sub