from django.urls import re_path

from .v1_views import V1RedeemView, V1RedemptionListView, V1RewardCatalogView
from .economy_views import WalletView, LedgerView, CatalogueView, PurchaseView, InventoryView, EquipView, PolicyView
from .staff_views import RuleView, ItemView
from materials.contribution_views import ContributionView, ContributionReviewView, ReviewQueueView

# Mounted under /api/v1/ in uniben_portal/urls.py.
urlpatterns = [
    re_path(r"^staff/contributions/?$", ReviewQueueView.as_view(), name="v1-staff-contributions"),
    re_path(r"^staff/contributions/(?P<pk>[0-9]+)/file/?$", ReviewQueueView.as_view(), name="v1-staff-contribution-file"),
    re_path(r"^staff/coins/rules/?$", RuleView.as_view(), name="v1-staff-coin-rules"),
    re_path(r"^staff/coins/catalogue/?$", ItemView.as_view(), name="v1-staff-coin-catalogue"),
    re_path(r"^contributions/?$", ContributionView.as_view(), name="v1-contributions"),
    re_path(r"^contributions/(?P<pk>[0-9]+)/review/?$", ContributionReviewView.as_view(), name="v1-contributions-review"),
    re_path(r"^coins/wallet/?$", WalletView.as_view(), name="v1-coins-wallet"),
    re_path(r"^coins/ledger/?$", LedgerView.as_view(), name="v1-coins-ledger"),
    re_path(r"^coins/policy/?$", PolicyView.as_view(), name="v1-coins-policy"),
    re_path(r"^coins/catalogue/?$", CatalogueView.as_view(), name="v1-coins-catalogue"),
    re_path(r"^coins/purchases/?$", PurchaseView.as_view(), name="v1-coins-purchases"),
    re_path(r"^coins/inventory/?$", InventoryView.as_view(), name="v1-coins-inventory"),
    re_path(r"^coins/equipment/?$", EquipView.as_view(), name="v1-coins-equipment"),
    re_path(r"^rewards/redeem/?$", V1RedeemView.as_view(), name="v1-rewards-redeem"),
    re_path(r"^rewards/catalog/?$", V1RewardCatalogView.as_view(), name="v1-rewards-catalog"),
    re_path(r"^rewards/redemptions/?$", V1RedemptionListView.as_view(), name="v1-rewards-redemptions"),
]
