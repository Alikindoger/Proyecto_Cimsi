extends Button


func _on_button_down() -> void:
	if SessionManager.token != "":
		await SessionManager.jugar()
	NetworkClient.connection()
	visible = false


func _on_log_out_pressed() -> void:
	NetworkClient.disconnect_from_server()
	await SessionManager.logout()
	get_tree().change_scene_to_file("res://menu.tscn")
