extends Node
## Test-only autoload for the pinned Godot TPS source. It does not replace the
## main scene, player, or graphics settings. Run in an isolated project copy.

const MIN_DISTANCE := 0.75 # World units, horizontal displacement only.
const PLAY_ACTIONS := ["move_forward", "view_right"]
const FRAME_TIMEOUT_MS := 180000

var output_dir := ""
var frames := 0
var last_stage := "initializing"
var done := false


func _ready() -> void:
	RenderingServer.frame_post_draw.connect(_count_draw)
	observe.call_deferred()


func _count_draw() -> void:
	frames += 1


func _process(_delta: float) -> void:
	if not done and Time.get_ticks_msec() > FRAME_TIMEOUT_MS:
		finish(20, "deadline at " + last_stage)


func finish(code: int, reason: String) -> void:
	if done:
		return
	done = true
	for action in PLAY_ACTIONS:
		Input.action_release(action)
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	print("TPS_RESULT code=", code, " post_draws=", frames, " reason=", reason)
	get_tree().quit(code)


func observe() -> void:
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--evidence="):
			output_dir = arg.trim_prefix("--evidence=")
	var renderer := RenderingServer.get_current_rendering_driver_name()
	var method := RenderingServer.get_current_rendering_method()
	var no_vulkan: bool = not ProjectSettings.get_setting("rendering/rendering_device/fallback_to_vulkan", true)
	var no_gl: bool = not ProjectSettings.get_setting("rendering/rendering_device/fallback_to_opengl3", true)
	print("TPS_RENDERER driver=", renderer, " method=", method, " display=", DisplayServer.get_name(),
		" adapter=", RenderingServer.get_video_adapter_name(), " fallback_disabled=", no_vulkan and no_gl)
	if not output_dir.is_absolute_path() or not DirAccess.dir_exists_absolute(output_dir):
		finish(21, "expected existing --evidence=absolute-path")
		return
	if renderer != "d3d12" or method != "forward_plus" or not no_vulkan or not no_gl or DisplayServer.get_name() == "headless":
		finish(22, "unexpected renderer or fallback policy")
		return

	last_stage = "menu"
	await get_tree().process_frame
	if done:
		return
	var main := get_tree().current_scene
	if main == null or main.scene_file_path != "res://main/main.tscn":
		finish(23, "upstream main scene not found")
		return
	var play: BaseButton = null
	for child in main.get_children():
		if child.scene_file_path == "res://menu/menu.tscn":
			play = child.get_node_or_null("UI/Main/Play") as BaseButton
	if play == null or not play.is_visible_in_tree() or play.disabled:
		finish(24, "upstream Play button is not available")
		return
	# Trigger the real menu callback and asynchronous resource loading path.
	last_stage = "loading level"
	print("TPS_PLAY button=", play.get_path())
	play.pressed.emit()

	var player: CharacterBody3D = null
	while player == null:
		await get_tree().process_frame
		if done:
			return
		for child in main.get_children():
			if child.scene_file_path == "res://level/level.tscn":
				player = child.get_node_or_null("SpawnedNodes/1") as CharacterBody3D
	last_stage = "settling in level"
	print("TPS_LEVEL player=", player.get_path(), " user_dir=", OS.get_user_data_dir(), " mode=", get_window().mode,
		" viewport=", get_viewport().get_visible_rect().size)
	for _i in range(24):
		await RenderingServer.frame_post_draw
		if done:
			return
	if not is_instance_valid(player) or get_viewport().get_camera_3d() == null:
		finish(25, "expected live player and active 3D camera")
		return

	last_stage = "before image"
	var start := player.global_position
	var camera := get_viewport().get_camera_3d()
	var start_view := -camera.global_basis.z.normalized()
	var before := capture("before")
	if before == null:
		return
	last_stage = "movement and camera input"
	var start_frames := frames
	Input.action_press("move_forward")
	for _i in range(40):
		await get_tree().physics_frame
		if done:
			return
	Input.action_release("move_forward")
	# A short, separate camera move gives an observable view change without
	# replacing the scene camera or relying on the player to avoid every wall.
	Input.action_press("view_right", 0.4)
	for _i in range(16):
		await get_tree().physics_frame
		if done:
			return
	Input.action_release("view_right")
	for _i in range(12):
		await RenderingServer.frame_post_draw
		if done:
			return
	if not is_instance_valid(player) or not is_instance_valid(camera) or get_viewport().get_camera_3d() != camera:
		finish(26, "player or active camera lost during input")
		return
	var end := player.global_position
	var travel := Vector2(end.x - start.x, end.z - start.z).length()
	var view_delta := rad_to_deg(start_view.angle_to(-camera.global_basis.z.normalized()))
	print("TPS_INPUT from=", start, " to=", end, " horizontal=", travel,
		" camera_degrees=", view_delta, " draws=", frames - start_frames)
	last_stage = "after image"
	var after := capture("after")
	if after == null:
		return
	if travel < MIN_DISTANCE or view_delta < 2.0 or frames - start_frames < 12 or not check_images(before, after):
		finish(27, "movement, camera, or rendered scene threshold failed")
		return
	finish(0, "gameplay evidence captured; visual review still required")


func capture(label: String) -> Image:
	var image := get_viewport().get_texture().get_image()
	if image == null or image.is_empty():
		finish(28, "empty " + label + " image")
		return null
	var code := image.save_png(output_dir.path_join(label + ".png"))
	print("TPS_FRAME label=", label, " size=", image.get_size(), " save=", code, " post_draw=", frames,
		" draw_calls=", RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME))
	if code != OK:
		finish(29, "saving " + label + " image failed")
		return null
	return image


func check_images(before: Image, after: Image) -> bool:
	if before.get_size() != after.get_size() or before.get_width() < 320 or before.get_height() < 180:
		return false
	# Fixed coarse samples across an inset of the viewport, excluding its
	# borders and most UI. Reject black/uniform and unchanged scenes. This
	# is a basic gameplay gate, not correctness parity with Windows.
	var lit_a := 0
	var lit_b := 0
	var changed := 0
	var min_a := 1.0
	var max_a := 0.0
	var min_b := 1.0
	var max_b := 0.0
	for j in range(4, 32):
		for i in range(4, 60):
			var x := int(i * before.get_width() / 64.0)
			var y := int(j * before.get_height() / 36.0)
			var a := before.get_pixel(x, y)
			var b := after.get_pixel(x, y)
			var la := a.get_luminance()
			var lb := b.get_luminance()
			min_a = minf(min_a, la)
			max_a = maxf(max_a, la)
			min_b = minf(min_b, lb)
			max_b = maxf(max_b, lb)
			lit_a += int(la >= 0.06)
			lit_b += int(lb >= 0.06)
			changed += int(maxf(absf(a.r - b.r), maxf(absf(a.g - b.g), absf(a.b - b.b))) >= 0.08)
	print("TPS_PIXELS samples=1568 lit_before=", lit_a, " lit_after=", lit_b, " changed=", changed,
		" contrast_before=", max_a - min_a, " contrast_after=", max_b - min_b)
	return lit_a >= 392 and lit_b >= 392 and changed >= 157 and max_a - min_a >= 0.15 and max_b - min_b >= 0.15
