cmake_minimum_required(VERSION 3.16)
project(chanemu CXX)
set(CMAKE_CXX_STANDARD 17)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
add_executable(chanemu chanemu.cpp fastnoise.cpp)
# -march=native: AVX2 on this laptop; -fopenmp-simd honours the `#pragma omp simd`
# hints without pulling in the OpenMP runtime.
target_compile_options(chanemu PRIVATE -O3 -march=native -fopenmp-simd -Wall -Wextra)
# Only the noise generator gets -ffast-math (vector logf/sinf/cosf from libmvec);
# chanemu.cpp relies on NaN checks that -ffast-math would remove.
set_source_files_properties(fastnoise.cpp PROPERTIES COMPILE_OPTIONS "-ffast-math")
target_link_libraries(chanemu PRIVATE m mvec)
install(TARGETS chanemu DESTINATION bin)
