# Native libraries must resolve from the installed directory after the build is retired.
file(GLOB libs "$ENV{MOC_HOME}/lib/*.so*")
foreach(lib IN LISTS libs)
  if(NOT IS_SYMLINK "${lib}")
    file(RPATH_REMOVE FILE "${lib}")
  endif()
endforeach()
