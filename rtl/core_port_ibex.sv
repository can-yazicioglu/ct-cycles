// Ibex behind the port that the test bench drives.
//
// Every core of this repository is wrapped in a module of the same name with the same ports, so
// one bench can measure all of them. IBEX_CONFIG is written by the build from a named entry of
// the ibex_configs.yaml of the pinned Ibex commit.

`include "ibex_config.svh"

module core_port
  import ibex_pkg::*;
(
  input  logic        clk_i,
  input  logic        rst_ni,

  output logic        instr_req_o,
  input  logic        instr_gnt_i,
  output logic [31:0] instr_addr_o,
  input  logic        instr_rvalid_i,
  input  logic [31:0] instr_rdata_i,

  output logic        data_req_o,
  input  logic        data_gnt_i,
  output logic [31:0] data_addr_o,
  output logic        data_we_o,
  output logic [3:0]  data_be_o,
  output logic [31:0] data_wdata_o,  // one cycle after the address, as on AHB
  input  logic        data_rvalid_i,
  input  logic [31:0] data_rdata_i,

  // One pulse per retired instruction, with its address.
  output logic        retire_o,
  output logic [31:0] retire_pc_o,

  // High when one of the core's own checks fails, or when an instruction traps.
  output logic        alert_o
);

  // With SecureIbex the core checks an error correcting code on everything it reads.
  logic [6:0]  instr_intg, data_intg;
  logic [31:0] unused_instr, unused_data;

  prim_secded_inv_39_32_enc u_instr_intg (
    .data_i (instr_rdata_i),
    .data_o ({instr_intg, unused_instr})
  );
  prim_secded_inv_39_32_enc u_data_intg (
    .data_i (data_rdata_i),
    .data_o ({data_intg, unused_data})
  );

  logic [31:0] data_wdata;
  always_ff @(posedge clk_i) data_wdata_o <= data_wdata;

  logic alert_minor, alert_major_internal, alert_major_bus, rvfi_trap;
  assign alert_o = alert_minor | alert_major_internal | alert_major_bus | (retire_o & rvfi_trap);

  // Ports that are left open are outputs that the bench does not read.
  /* verilator lint_off PINMISSING */
  ibex_top #(
    `IBEX_CONFIG
  ) u_ibex (
    .clk_i,
    .rst_ni,
    .test_en_i               (1'b0),
    .scan_rst_ni             (1'b1),
    .ram_cfg_icache_tag_i    ('{default: prim_ram_1p_pkg::RAM_1P_CFG_REQ_DEFAULT}),
    .ram_cfg_icache_data_i   ('{default: prim_ram_1p_pkg::RAM_1P_CFG_REQ_DEFAULT}),

    // Plain RISC-V, also in the configuration that can switch to CHERIoT.
    .cheriot_enable_i        (IbexMuBiOff),
    .cheriot_enable_shadow_i (IbexMuBiOff),
    .cheriot_enable_cmp_i    (IbexMuBiOff),
    .trvk_heap_base_addr_i   ('0),
    .trvk_revbm_gnt_i        (1'b0),
    .trvk_revbm_rvalid_i     (1'b0),
    .trvk_revbm_rdata_i      ('0),
    .trvk_revbm_rdata_intg_i ('0),
    .trvk_revbm_err_i        (1'b0),

    .hart_id_i               ('0),
    .boot_addr_i             (32'h0010_0000),  // the core starts 0x80 above this address

    .instr_req_o,
    .instr_gnt_i,
    .instr_rvalid_i,
    .instr_addr_o,
    .instr_rdata_i,
    .instr_rdata_intg_i      (instr_intg),
    .instr_err_i             (1'b0),

    .data_req_o,
    .data_gnt_i,
    .data_rvalid_i,
    .data_we_o,
    .data_be_o,
    .data_addr_o,
    .data_wdata_o            (data_wdata),
    .data_rdata_i,
    .data_rdata_intg_i       (data_intg),
    .data_tag_i              (IbexMuBiOff),
    .data_err_i              (1'b0),

    .irq_software_i          (1'b0),
    .irq_timer_i             (1'b0),
    .irq_external_i          (1'b0),
    .irq_fast_i              ('0),
    .irq_nm_i                (1'b0),

    // The cache keeps the key it has after reset, because nothing here asks for a new one.
    .scramble_key_valid_i    (1'b0),
    .scramble_key_i          ('0),
    .scramble_nonce_i        ('0),

    .debug_req_i             (1'b0),
    .fetch_enable_i          (IbexMuBiOn),
    .mcounteren_writable_i   (IbexMuBiOn),

    .rvfi_valid              (retire_o),
    .rvfi_pc_rdata           (retire_pc_o),
    .rvfi_trap               (rvfi_trap),

    .alert_minor_o           (alert_minor),
    .alert_major_internal_o  (alert_major_internal),
    .alert_major_bus_o       (alert_major_bus)
  );
  /* verilator lint_on PINMISSING */

endmodule
