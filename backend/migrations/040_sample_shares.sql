CREATE TABLE sample_authorizations (
    stop_id bigint PRIMARY KEY REFERENCES tour_stops(id),
    authorized boolean NOT NULL,
    actor bigint NOT NULL REFERENCES users(id),
    happened_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE wash_estimates
    ADD COLUMN voided_at timestamptz,
    ADD COLUMN void_donor_stop_id bigint REFERENCES tour_stops(id),
    ADD CHECK ((voided_at IS NULL) = (void_donor_stop_id IS NULL));
ALTER TABLE wash_estimates DROP CONSTRAINT wash_estimates_stop_id_target_on_key;
CREATE UNIQUE INDEX wash_estimates_live_target
    ON wash_estimates(stop_id, target_on) WHERE voided_at IS NULL;

CREATE TABLE estimate_samples (
    estimate_id bigint NOT NULL REFERENCES wash_estimates(id),
    seq_no integer NOT NULL CHECK (seq_no >= 1),
    donor_stop_id bigint NOT NULL REFERENCES tour_stops(id),
    received_sleeves integer NOT NULL CHECK (received_sleeves BETWEEN 0 AND 1000),
    PRIMARY KEY (estimate_id, seq_no, donor_stop_id)
);
