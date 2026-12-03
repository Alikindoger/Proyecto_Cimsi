extends Button




func _on_button_down() -> void:
	NetworkClient.connection()
	queue_free()


func _on_log_out_pressed() -> void:
	SessionManager.logout()
