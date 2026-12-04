"""Simulador EVM isolado da VERITY (ADR-0024).

Anvil só no loopback, chain ID 31337, contratos e contas sintéticos. A API pública executa
apenas cenários do catálogo de demonstração, sob snapshot, e restaura o estado ao final.
"""
