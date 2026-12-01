"""Whole-body QP for the local model, using the native wrist constraints."""
from vr_fairino_ik import FairinoQPIK


class FairinoDemoIK(FairinoQPIK):
    demo_only = True
