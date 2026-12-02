set(core "../../native")
idf_component_register(SRCS "main.c" "${core}/final_receiver.c"
    "${core}/finalist_features.c" "${core}/final_controller.c"
    INCLUDE_DIRS "." "${core}" REQUIRES esp_wifi esp_timer esp_event)
target_compile_options(${COMPONENT_LIB} PRIVATE -fstack-usage)
set_source_files_properties("${core}/final_receiver.c" "${core}/finalist_features.c"
    "${core}/final_controller.c" PROPERTIES COMPILE_OPTIONS "-std=c11;-Werror")
