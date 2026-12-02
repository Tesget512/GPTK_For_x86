StructuredBuffer<uint> input : register(t0);
RWStructuredBuffer<uint> output : register(u0);
groupshared uint shared_values[2];

[numthreads(128, 1, 1)]
void cs(uint3 tid : SV_DispatchThreadID)
{
#if DIVERGENT
    if (tid.x == 0) {
        uint index = input[1] & 1;
        shared_values[0] = input[0];
        output[1] = shared_values[index];
    }
#else
    uint index = input[1] & 1;
    shared_values[0] = input[0];
    output[1] = shared_values[index];
#endif

    GroupMemoryBarrierWithGroupSync();

    if (tid.x == 1)
        output[0] = shared_values[0];
}
