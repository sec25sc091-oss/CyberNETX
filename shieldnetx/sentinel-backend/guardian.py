class GuardianAlert:
    def __init__(self):
        pass
    
    def send_alert(self, message=None, **kwargs):
        if message is None and kwargs:
            message = (
                f"ShieldNetX Alert to {kwargs.get('guardian_number', 'guardian')}: "
                f"{kwargs.get('threat_type', 'Threat')} (score={kwargs.get('threat_score', 'N/A')}) "
                f"url={kwargs.get('url', '')}"
            )
        print(f"Alert: {message}")
        return True
