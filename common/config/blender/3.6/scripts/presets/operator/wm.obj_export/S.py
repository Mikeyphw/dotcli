import bpy
op = bpy.context.active_operator

op.filepath = '/media/mike/Games/Downloa/First/SimsTrouble - Deimos Hair/L0.obj'
op.export_animation = False
op.start_frame = 0
op.end_frame = 100
op.forward_axis = 'NEGATIVE_Z'
op.up_axis = 'Y'
op.global_scale = 1.0
op.apply_modifiers = True
op.export_eval_mode = 'DAG_EVAL_VIEWPORT'
op.export_selected_objects = True
op.export_uv = True
op.export_normals = True
op.export_colors = False
op.export_materials = False
op.export_pbr_extensions = False
op.path_mode = 'AUTO'
op.export_triangulated_mesh = False
op.export_curves_as_nurbs = False
op.export_object_groups = True
op.export_material_groups = False
op.export_vertex_groups = False
op.export_smooth_groups = False
op.smooth_group_bitflags = False
