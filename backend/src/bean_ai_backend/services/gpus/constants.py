# GpuCard's fields and the metrics of nvidia_gpu_exporter they come from.
CARD_METRICS = {
    "celsius": "nvidia_smi_temperature_gpu",
    "load": "nvidia_smi_utilization_gpu_ratio",
    "fan": "nvidia_smi_fan_speed_ratio",
    "memory_used_bytes": "nvidia_smi_memory_used_bytes",
    "memory_total_bytes": "nvidia_smi_memory_total_bytes",
    "watts": "nvidia_smi_power_draw_watts",
    "watts_limit": "nvidia_smi_enforced_power_limit_watts",
}
# Its labels say which card is which.
CARD_INFO = "nvidia_smi_gpu_info"
CARDS_QUERY = f'{{__name__=~"{"|".join([CARD_INFO, *CARD_METRICS.values()])}"}}'

# vLLM reports these when a reply is finished. `> 0` leaves out the minutes without one, so
# last_over_time finds the latest minutes that had some.
LAST_SPEED_QUERY = """
last_over_time((
  sum(increase(vllm:request_generation_tokens_sum[2m]))
  / (sum(increase(vllm:request_decode_time_seconds_sum[2m])) > 0)
)[6h:1m])
"""
